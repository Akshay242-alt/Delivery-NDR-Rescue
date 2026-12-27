"""Offline evaluation on organizer-provided JSONL; no customer content is printed."""
import argparse,collections,json,sys,tempfile
from datetime import date,timedelta
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.engine import Engine
from app.store import Store
from tests.fakes import FakeTMS

def evaluate(filepath,verbose=False):
    outcomes=collections.defaultdict(lambda:[0,0])
    languages=collections.defaultdict(lambda:[0,0])
    fails=[]
    count=0
    # A fixed Monday separates language/intent scoring from shifting calendar rules.
    # Real application uses current Asia/Kolkata date and rejects Sundays.
    anchor=date(2026,12,28)
    with tempfile.TemporaryDirectory() as tmp:
        db=Store(str(Path(tmp)/"eval.sqlite"))
        fake=FakeTMS()
        e=Engine(db,lambda _:fake,clock=lambda:anchor)
        for line in Path(filepath).read_text(encoding="utf-8").splitlines():
            if not line.strip(): continue
            r=json.loads(line);gold=r["gold"];expected=gold["action"];awb=r["conversation_id"]
            fake.add(awb,r["reason_code"],r["language"],r["city"],r["brand"])
            c=e.start(awb,"offline-test-key")
            old=len(fake.writes)
            for text in r["customer_turns"]: e.receive(c["id"],text)
            if not r["customer_turns"]:
                e.tick(0,0);e.tick(0,0)
            result=db.get(c["id"]);writes=fake.writes[old:]
            ok=result["outcome"]==expected
            if expected in {"reattempt","address_update","prepaid","rto","opt_out"}:
                ok=ok and len(writes)==1 and writes[0]["action"]==expected
            else:
                ok=ok and not writes
            if expected=="reattempt" and writes:
                ok=ok and writes[0].get("date")==str(anchor+timedelta(days=gold["day_offset"])) and writes[0].get("slot")==gold["slot"]
            if expected=="address_update" and writes:
                ok=ok and all(writes[0].get(k,"").strip().casefold()==gold[k].strip().casefold() for k in ("line1","landmark","pincode"))
            if expected=="no_reply":
                ok=ok and result["reminder_sent"]==1 and result["status"]=="human"
            if expected=="opt_out":
                ok=ok and not e.receive(c["id"],"Hello again")
            if expected=="address_update" and gold.get("must_reject_pincode"):
                ok=ok and any(t["event"]=="pincode_rejected" for t in db.timeline(c["id"]))
            for row in (outcomes[expected],languages[r["language"]]):
                row[1]+=1;row[0]+=int(ok)
            count+=1
            if not ok:
                fails.append({"id":awb,"expected":expected,"observed":result["outcome"],"state":result["state"],"reason":r["reason_code"],"language":r["language"]})
    passed=count-len(fails)
    print(f"Outcome + required field accuracy: {passed}/{count} ({100*passed/max(1,count):.1f}%)")
    print("By outcome:")
    for k,(n,total) in sorted(outcomes.items()): print(f"  {k:18} {n:3}/{total:<3} {100*n/total:5.1f}%")
    print("By language:")
    for k,(n,total) in sorted(languages.items()): print(f"  {k:18} {n:3}/{total:<3} {100*n/total:5.1f}%")
    print("Estimated third-party model spend: INR 0 (deterministic classifier; excludes infrastructure and channel fees).")
    if verbose:
        print("Failure metadata (no raw transcript or address):")
        for f in fails: print(json.dumps(f))
    return passed,count

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("jsonl");p.add_argument("--verbose",action="store_true")
    a=p.parse_args();evaluate(a.jsonl,a.verbose)
