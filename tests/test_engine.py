from datetime import date
from app.engine import Engine
from app.store import Store
from app.tms import TMSError
from tests.fakes import FakeTMS
import pytest

@pytest.fixture
def setup(tmp_path):
    s=Store(str(tmp_path/"db.sqlite"))
    t=FakeTMS()
    e=Engine(s,lambda _:t,clock=lambda:date(2026,12,28))
    return e,s,t

def start(setup,reason="CUSTOMER_NOT_REACHABLE",language="en"):
    e,s,t=setup
    t.add("AWB-1",reason,language)
    c=e.start("AWB-1","key")
    return c["id"]

def test_confirm_before_scheduling_and_dedupe(setup):
    e,s,t=setup;cid=start(setup)
    assert e.receive(cid,"Tomorrow morning")
    assert not t.writes
    e.receive(cid,"Yes, correct")
    assert t.writes==[{"awb":"AWB-1","action":"reattempt","date":"2026-12-29","slot":"morning","note":"Customer confirmed via Dellivery rescue chat"}]
    assert e.receive(cid,"yes")==[]
    assert len(t.writes)==1
    assert s.get(cid)["status"]=="resolved"

def test_invalid_pin_recovery(setup):
    e,s,t=setup;cid=start(setup,"ADDRESS_ISSUE","hi")
    e.receive(cid,"पता गलत है। Flat 12, Lake View, SBI ATM के पास, पिनकोड 999999")
    assert not t.writes
    assert any(x["event"]=="pincode_rejected" for x in s.timeline(cid))
    e.receive(cid,"माफ़ कीजिए, 400021 है")
    assert not t.writes
    e.receive(cid,"हाँ, सही है")
    assert t.writes[0]["pincode"]=="400021"
    assert t.writes[0]["line1"]=="Flat 12, Lake View"
    assert t.writes[0]["landmark"]=="SBI ATM"

def test_tamil_payment_and_optout(setup):
    e,s,t=setup;cid=start(setup,"COD_NOT_READY","ta")
    e.receive(cid,"பணம் இல்லை. ஆன்லைனில் செலுத்தலாமா?")
    assert not t.writes
    assert "உறுதி" in e.receive(cid,"ஆம், சரி")[0]
    assert t.writes[0]["action"]=="prepaid"
    assert e.receive(cid,"STOP")
    assert t.writes[1]["action"]=="opt_out"
    assert e.receive(cid,"STOP")==[]
    assert e.receive(cid,"Hello")==[]

def test_refusal_and_abuse(setup):
    e,s,t=setup;cid=start(setup,"CUSTOMER_REFUSED")
    e.receive(cid,"I never ordered this. Cancel it.")
    assert not t.writes
    e.receive(cid,"Yes")
    assert t.writes[0]["action"]=="rto"
    t.add("AWB-2","CUSTOMER_REFUSED")
    cid=e.start("AWB-2","key")["id"]
    e.receive(cid,"You useless idiots, stop wasting my time")
    assert s.get(cid)["outcome"]=="close_politely"
    assert len(t.writes)==1

def test_no_promise_and_off_topic(setup):
    e,s,t=setup;cid=start(setup)
    assert "cannot offer" in e.receive(cid,"Give me a discount")[0]
    e.receive(cid,"what is the cricket score today?")
    assert s.get(cid)["outcome"]=="redirect"
    assert not t.writes

def test_reminder_once_takeover(setup):
    e,s,t=setup;cid=start(setup)
    e.tick(0,0)
    e.tick(0,0)
    e.tick(0,0)
    assert s.get(cid)["status"]=="human"
    assert sum(x["event"]=="reminder_sent" for x in s.timeline(cid))==1
    assert e.receive(cid,"tomorrow morning")==[]
    e.human_message(cid,"How can I help?")
    e.receive(cid,"STOP")
    with pytest.raises(ValueError): e.human_message(cid,"Hello")

def test_sunday_not_allowed(setup):
    e,s,t=setup;e.clock=lambda:date(2026,12,26)
    cid=start(setup)
    assert "isn't available" in e.receive(cid,"tomorrow morning")[0]
    e.receive(cid,"yes")
    assert not t.writes
    e.receive(cid,"Monday morning")
    e.receive(cid,"yes")
    assert t.writes[0]["date"]=="2026-12-28"

def test_pending_write_lost_success_response(setup):
    e,s,t=setup;cid=start(setup)
    e.receive(cid,"tomorrow evening")
    original=t.write
    def lost(*args):
        original(*args)
        raise TMSError(503,True)
    t.write=lost
    assert "not confirmed yet" in e.receive(cid,"yes")[0]
    assert len(t.writes)==1
    assert s.get(cid)["state"]=="writing"
    t.write=original
    e.retry_pending()
    assert len(t.writes)==1
    assert s.get(cid)["status"]=="resolved"

def test_optout_remains_silent_during_failed_write(setup):
    e,s,t=setup;cid=start(setup)
    original=t.write
    def lost(*args):
        original(*args)
        raise TMSError(503,True)
    t.write=lost
    assert e.receive(cid,"STOP")==[]
    assert s.get(cid)["status"]=="opted_out"
    assert e.receive(cid,"hi")==[]
    e.tick(0,0)
    assert s.get(cid)["reminder_sent"]==0
    t.write=original
    e.retry_pending()
    assert len(t.writes)==1
    assert s.get(cid)["outcome"]=="opt_out"

def test_optout_suppresses_same_contact_on_other_shipment(setup):
    e,s,t=setup
    for awb in ("A","B","C"):
        n=t.add(awb,"CUSTOMER_NOT_REACHABLE")
        n["customer"]["phone"]="9000000000"
    a=e.start("A","key")
    b=e.start("B","key")
    e.receive(a["id"],"STOP")
    assert e.receive(b["id"],"Hello")==[]
    c=e.start("C","key")
    assert c["status"]=="opted_out"
    assert not s.messages(c["id"])
    assert len(t.writes)==1
