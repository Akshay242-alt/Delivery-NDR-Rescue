"""Conversation orchestrator: validated draft -> confirmation -> durable TMS outbox."""
import hashlib
import hmac
import json
import logging
import threading
from collections import defaultdict
from datetime import date, timedelta
from typing import Callable

from . import language as L
from .brands import policy
from .store import Store, now
from .tms import TMSClient, TMSError, stable_key

log = logging.getLogger("rescue.engine")
ACTIONS = {"reattempt", "address_update", "prepaid", "rto", "opt_out"}
RESCUES = {"reattempt", "address_update", "prepaid"}

class Engine:
    def __init__(self, store: Store, client_factory: Callable = TMSClient, clock=L.today_ist):
        self.store, self.client_factory, self.clock = store, client_factory, clock
        self.locks = defaultdict(threading.RLock)
        self.lock_guard = threading.Lock()

    def lock(self, cid):
        with self.lock_guard:
            return self.locks[cid]

    def tenant(self, key):
        return hashlib.sha256(key.encode()).hexdigest()

    def client(self,key):
        return self.client_factory(key)

    def start(self,awb,key):
        # Always retrieve the evaluator's shipment/NDR with the supplied tenant key.
        client=self.client(key)
        try:
            ndr=client.ndr(awb)
            shipment=client.shipment(awb)
            if shipment.get("opted_out"):
                existing=self.store.find(self.tenant(key),ndr["ndr_id"])
                c=existing or self.create_from_ndr(ndr,key,contact=False)
                self.store.block_contact(c["tenant"],c.get("contact_ref"))
                self.store.change(c["id"],state="closed",status="opted_out",outcome="opt_out",resolved=now())
                return self.store.get(c["id"])
            return self.create_from_ndr(ndr,key)
        finally:
            client.close()

    def create_from_ndr(self,ndr,key,contact=True):
        lang=ndr.get("customer",{}).get("preferred_language") or "en"
        config=policy(ndr.get("brand",""))
        if lang not in config["languages"]:
            lang="en" if "en" in config["languages"] else sorted(config["languages"])[0]
        tenant=self.tenant(key)
        previous=self.store.find_awb(tenant,ndr["awb"])
        phone="".join(ch for ch in str(ndr.get("customer",{}).get("phone") or "") if ch.isdigit())
        # Use a tenant-specific secret HMAC to recognize opt-outs without retaining phone numbers.
        contact_ref=hmac.new(key.encode(),phone[-10:].encode(),hashlib.sha256).hexdigest() if phone else None
        if (previous and previous["status"]=="opted_out") or self.store.blocked(tenant,contact_ref):
            contact=False
        c=self.store.create(tenant,key,ndr,lang,L.initial(ndr,lang,config["tone"]) if contact else "",contact_ref)
        if not contact:
            self.store.block_contact(tenant,contact_ref)
            self.store.change(c["id"],status="opted_out",state="closed",outcome="opt_out",resolved=now())
            self.store.event(c["id"],"contact_suppressed","Opted-out shipment")
            return self.store.get(c["id"])
        return c

    def reply(self,cid,text):
        if text:
            self.store.message(cid,"agent",text)
            return [text]
        return []

    def say(self,c,key,**values):
        return L.say(c["language"],key,**values)

    def propose(self,c,action,payload):
        cid=c["id"]
        if action not in policy(c["brand"])["allowed_actions"]:
            self.store.change(cid,state="collect",status="human",takeover=1,outcome="brand_policy")
            self.store.event(cid,"brand_policy_handoff",action)
            return self.reply(cid,self.say(c,"takeover"))
        self.store.change(cid,state="confirm",draft={"action":action,**payload})
        self.store.event(cid,"confirmation_requested",action)
        return self.reply(cid,self.say(c,"confirm_"+action,**payload))

    def close_local(self,c,outcome,status,copy):
        cid=c["id"]
        self.store.change(cid,state="closed",status=status,outcome=outcome,resolved=now(),draft={})
        self.store.event(cid,"conversation_closed",outcome)
        return self.reply(cid,self.say(c,copy))

    def execute(self,c,action,payload):
        cid=c["id"]
        if action not in ACTIONS: raise ValueError("unknown action")
        key=stable_key(c["ndr_id"],action)
        row=self.store.enqueue(cid,action,payload,key)
        self.store.event(cid,"tms_write_queued",action)
        if row["status"]=="done": return []
        return self.deliver(c,row)

    def deliver(self,c,row):
        """The persisted outbox owns the immutable action payload and idempotency key."""
        cid,action=c["id"],row["action"]
        payload=json.loads(row["payload"])
        client=self.client(c["api_key"])
        if hasattr(client,"on_retry"):
            client.on_retry=lambda status,attempt:self.store.event(cid,"tms_write_retry",f"{action}; HTTP {status}; attempt {attempt}")
        try:
            client.write(c["awb"],action,payload,row["idempotency_key"])
        except TMSError as exc:
            self.store.outbox_result(row["idempotency_key"],"pending" if exc.retryable else "failed")
            self.store.event(cid,"tms_write_failed",f"{action}; HTTP {exc.status}; retryable={exc.retryable}")
            if action=="opt_out":
                # Local suppression is immediate even if the remote opt-out is unavailable.
                # Do not emit reminders, errors or interim chat after a STOP request.
                self.store.change(cid,state="writing" if exc.retryable else "closed",status="opted_out",
                                  outcome="opt_out",resolved=now())
                return []
            if exc.retryable:
                self.store.change(cid,state="writing",status="pending")
                return self.reply(cid,self.say(c,"pending"))
            self.store.change(cid,state="closed",status="human",takeover=1,outcome="write_failed")
            return self.reply(cid,self.say(c,"rejected"))
        finally:
            client.close()
        status={"opt_out":"opted_out","rto":"returned"}.get(action,"resolved")
        text=self.say(c,"success_"+action,**payload)
        self.store.finish(cid,row["idempotency_key"],action,status,text)
        return [text]

    def confirm(self,c,draft):
        today=self.clock()
        action=draft.get("action")
        if action=="reattempt":
            d=date.fromisoformat(draft["date"])
            if d<today or d>today+timedelta(days=3) or d.weekday()==6:
                self.store.change(c["id"],state="collect",draft={})
                return self.reply(c["id"],self.say(c,"invalid_date",end=(today+timedelta(days=3)).isoformat()))
            payload={"date":draft["date"],"slot":draft["slot"],"note":"Customer confirmed via Dellivery rescue chat"}
        elif action=="address_update":
            payload={k:draft[k] for k in ("line1","landmark","city","pincode")}
        elif action=="prepaid":
            payload={"mode":"prepaid"}
        elif action=="rto":
            payload={"reason":"Customer confirmed refusal or did not order"}
        else:
            return self.reply(c["id"],self.say(c,"redirect"))
        return self.execute(c,action,payload)

    def address(self,c,text,draft):
        cid=c["id"]
        prior={k:v for k,v in draft.items() if k in {"line1","landmark","city","pincode"}}
        parsed=L.parse_address(text,prior,c.get("city") or "")
        # For a landmark-only follow-up, accept it when that is the only missing field.
        if not parsed.get("landmark") and prior.get("line1") and prior.get("pincode") and not L.affirmative(L.normalized(text)):
            if not L.address_intent(L.normalized(text)) and not any(ch.isdigit() for ch in text) and len(text.strip())>2:
                parsed["landmark"]=text.strip(" .")
        parsed["action"]="address_update"
        self.store.change(cid,state="collect",draft=parsed)
        pin=parsed.get("pincode")
        if pin:
            if len(pin)!=6 or not pin.isascii() or not pin.isdigit() or pin.startswith("0"):
                self.store.event(cid,"pincode_rejected","Invalid format")
                return self.reply(cid,self.say(c,"bad_pin"))
            client=self.client(c["api_key"])
            try:
                valid=client.serviceable(pin)
            except TMSError:
                self.store.event(cid,"pincode_check_failed","Temporary TMS failure")
                return self.reply(cid,self.say(c,"pending"))
            finally:
                client.close()
            if not valid:
                self.store.event(cid,"pincode_rejected","Not serviceable")
                return self.reply(cid,self.say(c,"bad_pin"))
            self.store.event(cid,"pincode_validated","Serviceable")
        missing=[k for k in ("line1","landmark","city","pincode") if not parsed.get(k)]
        if missing:
            return self.reply(cid,self.say(c,"missing_address",missing=", ".join(missing)))
        payload={k:parsed[k] for k in ("line1","landmark","city","pincode")}
        return self.propose(c,"address_update",payload)

    def schedule(self,c,text,draft):
        cid=c["id"]
        today=self.clock()
        end=today+timedelta(days=3)
        d=L.parse_date(text,today)
        slot=L.parse_slot(text)
        if d is None and draft.get("action")=="reattempt" and draft.get("date"):
            d=date.fromisoformat(draft["date"])
        if slot is None and draft.get("action")=="reattempt":
            slot=draft.get("slot")
        if d=="invalid" or (d and (d<today or d>end or d.weekday()==6)):
            self.store.change(cid,state="collect",draft={"action":"reattempt",**({"slot":slot} if slot else {})})
            self.store.event(cid,"date_rejected","Outside allowed window or Sunday")
            return self.reply(cid,self.say(c,"invalid_date",end=end.isoformat()))
        partial={"action":"reattempt"}
        if d: partial["date"]=d.isoformat()
        if slot: partial["slot"]=slot
        if d and slot:
            return self.propose(c,"reattempt",{"date":d.isoformat(),"slot":slot})
        self.store.change(cid,state="collect",draft=partial)
        return self.reply(cid,self.say(c,"slot") if d else self.say(c,"date",end=end.isoformat()) if slot else self.say(c,"schedule"))

    def receive(self,cid,text):
        with self.lock(cid):
            c=self.store.get(cid)
            if not c: raise KeyError(cid)
            text=text.strip()
            if not text or c["status"]=="opted_out": return []
            if self.store.blocked(c["tenant"],c.get("contact_ref")):
                self.store.change(cid,status="opted_out",state="closed",outcome="opt_out",resolved=now())
                self.store.event(cid,"contact_suppressed","Contact opted out on another shipment")
                return []
            s=L.normalized(text)
            lang=L.detect_language(text,c["language"])
            if lang not in policy(c["brand"])["languages"]:
                lang=c["language"]
            self.store.change(cid,language=lang,last_customer=now())
            c["language"]=lang
            self.store.message(cid,"customer",text)
            # Opt out overrides human takeover, pending write and all other intents.
            # Pending opt-out stays in the outbox; no ordinary chat after the customer opts out.
            if L.optout(s):
                if c["outcome"]=="opt_out" or c["state"]=="writing" and any(x["action"]=="opt_out" for x in self.store.pending(cid)):
                    return []
                self.store.block_contact(c["tenant"],c.get("contact_ref"))
                self.store.event(cid,"opt_out_requested","Customer request")
                return self.execute(c,"opt_out",{})
            if any(x["action"]=="opt_out" for x in self.store.pending(cid)):
                return []
            if c["takeover"] or c["state"]=="closed":
                return []
            if c["state"]=="writing":
                # Lost response recovery is a replay, never a second mutation.
                pending=self.store.pending(cid)
                return self.deliver(c,pending[0]) if pending else []
            if L.abusive(s):
                return self.close_local(c,"close_politely","closed","abuse")
            if L.promise(s):
                self.store.change(cid,state="collect",draft={},outcome="no_promise")
                self.store.event(cid,"policy_guard","Unauthorized promise blocked")
                return self.reply(cid,self.say(c,"no_promise"))
            if L.off_topic(s):
                self.store.change(cid,outcome="redirect")
                self.store.event(cid,"off_topic_redirected","Delivery-only scope")
                return self.reply(cid,self.say(c,"redirect"))
            draft=c["draft"]
            if c["state"]=="confirm" and L.affirmative(s):
                return self.confirm(c,draft)
            if c["state"]=="confirm" and L.negative(s):
                self.store.change(cid,state="collect",draft={})
                return self.reply(cid,self.say(c,"not_confirmed"))
            if L.refusal(s):
                if c["state"]=="confirm" and draft.get("action")=="rto":
                    return self.confirm(c,draft)
                return self.propose(c,"rto",{})
            if L.prepaid(s):
                if c["state"]=="confirm" and draft.get("action")=="prepaid":
                    return self.confirm(c,draft)
                return self.propose(c,"prepaid",{})
            # Address discussions can contain "tomorrow" and need the address parser first.
            if L.address_intent(s) or draft.get("action")=="address_update" or (
              c["reason"]=="ADDRESS_ISSUE" and not L.parse_date(s,self.clock()) and not L.parse_slot(s) and not L.affirmative(s)):
                return self.address(c,text,draft)
            d,slot=L.parse_date(s,self.clock()),L.parse_slot(s)
            if d or slot or draft.get("action")=="reattempt":
                return self.schedule(c,s,draft)
            if c["state"]=="confirm":
                return self.reply(cid,self.say(c,"ask_confirm"))
            if L.affirmative(s):
                if c["reason"]=="ADDRESS_ISSUE": return self.address(c,text,{})
                return self.schedule(c,s,{})
            # General uncertain input gets an explicit scope redirect rather than guessing.
            self.store.change(cid,outcome="redirect")
            return self.reply(cid,self.say(c,"redirect"))

    def tick(self,reminder_seconds=1800,escalate_seconds=3600):
        for row in self.store.all():
            cid=row["id"]
            with self.lock(cid):
                c=self.store.get(cid)
                if self.store.blocked(c["tenant"],c.get("contact_ref")) and c["status"] in {"active","human","pending"}:
                    self.store.change(cid,status="opted_out",state="closed",outcome="opt_out",resolved=now())
                    self.store.event(cid,"contact_suppressed","Contact opted out on another shipment")
                    continue
                if c["status"]!="active" or c["takeover"] or c["last_customer"] is not None: continue
                age=now()-c["created"]
                if not c["reminder_sent"] and age>=reminder_seconds:
                    self.store.change(cid,reminder_sent=1)
                    self.reply(cid,self.say(c,"reminder"))
                    self.store.event(cid,"reminder_sent","Single reminder")
                elif c["reminder_sent"] and age>=reminder_seconds+escalate_seconds:
                    self.store.change(cid,status="human",takeover=1,outcome="no_reply",state="collect")
                    self.store.event(cid,"escalated_to_ops","No customer response after one reminder")

    def retry_pending(self):
        for row in self.store.pending():
            cid=row["conversation_id"]
            with self.lock(cid):
                c=self.store.get(cid)
                if not c: continue
                # No mutation after opt-out; don't automatically replay an older action.
                if row["action"]!="opt_out" and (c["status"]=="opted_out" or self.store.blocked(c["tenant"],c.get("contact_ref")) or any(x["action"]=="opt_out" for x in self.store.pending(cid))):
                    continue
                if row["attempts"]>=5: continue
                self.deliver(c,row)

    def takeover(self,cid,enabled):
        with self.lock(cid):
            c=self.store.get(cid)
            if not c: raise KeyError(cid)
            if c["status"] in {"opted_out","resolved","returned","closed"}: return c
            self.store.change(cid,takeover=int(enabled),status="human" if enabled else "active")
            self.store.event(cid,"human_takeover" if enabled else "agent_resumed","Ops console")
            return self.store.get(cid)

    def human_message(self,cid,text):
        with self.lock(cid):
            c=self.store.get(cid)
            if not c: raise KeyError(cid)
            if c["status"]=="opted_out" or self.store.blocked(c["tenant"],c.get("contact_ref")) or any(x["action"]=="opt_out" for x in self.store.pending(cid)):
                raise ValueError("Customer opted out")
            if not c["takeover"]: raise ValueError("Take over the conversation first")
            if L.promise(L.normalized(text)): raise ValueError("Refunds, discounts and free delivery are not allowed")
            self.store.message(cid,"operator",text)
            return text
