from fastapi.testclient import TestClient
from app import main
from app.engine import Engine
from app.store import Store
from tests.fakes import FakeTMS

def test_exact_eval_contract_and_flag(tmp_path,monkeypatch):
    t=FakeTMS()
    t.add("AWB-API","CUSTOMER_NOT_REACHABLE","en")
    s=Store(str(tmp_path/"api.sqlite"))
    e=Engine(s,lambda _:t)
    monkeypatch.setattr(main,"store",s)
    monkeypatch.setattr(main,"engine",e)
    monkeypatch.setenv("POLL_ENABLED","false")
    monkeypatch.delenv("TMS_API_KEY",raising=False)
    monkeypatch.setenv("EVAL_ENABLED","false")
    with TestClient(main.app) as client:
        assert client.post("/api/eval/conversations",json={"awb":"AWB-API","tms_api_key":"test-key"}).status_code==404
        monkeypatch.setenv("EVAL_ENABLED","true")
        r=client.post("/api/eval/conversations",json={"awb":"AWB-API","tms_api_key":"test-key"})
        assert r.status_code==200
        d=r.json()
        assert set(d)=={"conversation_id","messages"}
        assert set(d["messages"][0])=={"text"}
        cid=d["conversation_id"]
        r=client.post(f"/api/eval/conversations/{cid}/messages",json={"text":"STOP"})
        assert r.status_code==200 and set(r.json())=={"messages"}
        assert t.writes[0]["action"]=="opt_out"
        assert client.post(f"/api/eval/conversations/{cid}/messages",json={"text":"hello"}).json()=={"messages":[]}
        assert client.get("/api/ops/metrics").json()["resolved"]==1
        monkeypatch.setenv("OPS_KEY","secret-example")
        assert client.get("/api/ops/conversations").status_code==401
        assert client.get("/api/ops/conversations",headers={"X-Ops-Key":"secret-example"}).status_code==200
