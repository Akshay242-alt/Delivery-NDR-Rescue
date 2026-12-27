"""Create a fresh NDR and smoke-test a deployed evaluation URL without printing keys/PII."""
import argparse,os,sys
from datetime import date,timedelta
from pathlib import Path
from uuid import uuid4
import httpx
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.tms import TMSClient,stable_key
from app.language import today_ist

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--url",default="http://127.0.0.1:8000")
    a=p.parse_args()
    key=os.environ.get("TMS_API_KEY")
    if not key: raise SystemExit("Set TMS_API_KEY in your shell (never commit it).")
    tms=TMSClient(key)
    try:
        ndr=tms.request("POST","/v1/sandbox/ndr",data={"reason_code":"CUSTOMER_NOT_REACHABLE","language":"en","customer_name":"Smoke Demo"},idem=stable_key(uuid4().hex,"smoke"))
        awb=ndr["awb"]
        today=today_ist()
        delivery=today+timedelta(days=1)
        if delivery.weekday()==6: delivery+=timedelta(days=1)
        with httpx.Client(base_url=a.url,timeout=90) as client:
            health=client.get("/health");health.raise_for_status()
            assert health.json()["eval_enabled"], "EVAL_ENABLED must be true"
            start=client.post("/api/eval/conversations",json={"awb":awb,"tms_api_key":key});start.raise_for_status()
            cid=start.json()["conversation_id"]
            first=client.post(f"/api/eval/conversations/{cid}/messages",json={"text":f"Please deliver {delivery.isoformat()} in the morning"});first.raise_for_status()
            assert first.json()["messages"],"No confirmation prompt"
            confirmation=client.post(f"/api/eval/conversations/{cid}/messages",json={"text":"Yes, correct"});confirmation.raise_for_status()
            # Duplicate confirmation should not generate a second reschedule.
            client.post(f"/api/eval/conversations/{cid}/messages",json={"text":"Yes, correct"}).raise_for_status()
        shipment=tms.shipment(awb)
        assert shipment["status"]=="REATTEMPT_SCHEDULED", f"Unexpected TMS status {shipment['status']}"
        assert shipment["next_attempt"]=={"date":delivery.isoformat(),"slot":"morning"}
        assert sum(x["event"]=="REATTEMPT_SCHEDULED" for x in shipment["timeline"])==1
        print("PASS: evaluator hook, localized confirmation, live TMS re-attempt and duplicate confirmation.")
    finally: tms.close()

if __name__=="__main__": main()
