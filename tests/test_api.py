from fastapi.testclient import TestClient

from app import main
from app.store import Store
from app.engine import Engine
from tests.fakes import FakeTMS


def test_exact_eval_contract_and_flag(tmp_path, monkeypatch):
    t = FakeTMS()
    t.add("AWB-API", "CUSTOMER_NOT_REACHABLE", "en")

    s = Store(str(tmp_path / "api.sqlite"))
    e = Engine(s, lambda _: t)

    monkeypatch.setattr(main, "store", s)
    monkeypatch.setattr(main, "engine", e)

    monkeypatch.setenv("POLL_ENABLED", "false")
    monkeypatch.delenv("TMS_API_KEY", raising=False)
    monkeypatch.setenv("EVAL_ENABLED", "false")

    # Disable operations authentication for this test only.
    monkeypatch.setenv("OPS_KEY", "")

    with TestClient(main.app) as client:

        # Evaluation API must be disabled initially.
        r = client.post(
            "/api/eval/conversations",
            json={
                "awb": "AWB-API",
                "tms_api_key": "test-key"
            }
        )

        assert r.status_code == 404

        # Enable evaluation API.
        monkeypatch.setenv("EVAL_ENABLED", "true")

        r = client.post(
            "/api/eval/conversations",
            json={
                "awb": "AWB-API",
                "tms_api_key": "test-key"
            }
        )

        assert r.status_code == 200

        d = r.json()

        assert set(d) == {"conversation_id", "messages"}
        assert set(d["messages"][0]) == {"text"}

        cid = d["conversation_id"]

        # Customer opts out.
        r = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "STOP"}
        )

        assert r.status_code == 200
        assert set(r.json()) == {"messages"}
        assert t.writes[0]["action"] == "opt_out"

        # Further messages should not be processed.
        r = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "hello"}
        )

        assert r.status_code == 200
        assert r.json() == {"messages": []}

        # Verify operations metrics.
        r = client.get("/api/ops/metrics")

        assert r.status_code == 200
        assert r.json()["resolved"] == 1