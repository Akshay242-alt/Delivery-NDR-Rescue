
"""FastAPI server: exact evaluator contract, customer chat, operations and polling."""

import os
import hmac
import logging
import threading
import time

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Depends, Header, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import Engine, RESCUES
from .store import Store
from .tms import TMSClient, TMSError, stable_key


logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s"
)

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

log = logging.getLogger("rescue")

STATIC = Path(__file__).with_name("static")
store = Store()
engine = Engine(store)

stop = threading.Event()
sync_lock = threading.Lock()

poll_status = {
    "running": False,
    "last_sync": None,
    "imported": 0,
    "error": None
}


def flag(name, default=False):
    return os.getenv(
        name,
        "true" if default else "false"
    ).lower() in {"1", "true", "yes", "on"}


def poll(key, max_items=2000):
    if not sync_lock.acquire(blocking=False):
        return {"imported": 0, "message": "Sync already running"}

    poll_status.update(running=True, error=None)

    client = None
    imported = 0

    try:
        client = TMSClient(key)

        for i, ndr in enumerate(client.iter_ndrs()):
            if stop.is_set() or i >= max_items:
                break

            if not store.find(engine.tenant(key), ndr["ndr_id"]):
                engine.create_from_ndr(ndr, key)
                imported += 1

        poll_status.update(
            last_sync=time.time(),
            imported=imported
        )

        return {"imported": imported}

    except TMSError as exc:
        poll_status["error"] = str(exc)
        raise

    finally:
        if client:
            client.close()

        poll_status["running"] = False
        sync_lock.release()


def maintenance_loop():
    while not stop.wait(5):
        try:
            engine.tick(
                int(os.getenv("REMINDER_SECONDS", "1800")),
                int(os.getenv("ESCALATE_SECONDS", "3600"))
            )
            engine.retry_pending()

        except Exception:
            log.error("Maintenance iteration failed")


def poll_loop():
    key = os.getenv("TMS_API_KEY", "")

    if not key:
        return

    while not stop.is_set():
        try:
            poll(key)

        except Exception:
            log.warning("TMS polling failed; scheduled retry")

        stop.wait(int(os.getenv("POLL_INTERVAL_SECONDS", "120")))


@asynccontextmanager
async def lifespan(app):
    stop.clear()

    threads = [
        threading.Thread(
            target=maintenance_loop,
            daemon=True
        )
    ]

    if os.getenv("TMS_API_KEY") and flag("POLL_ENABLED", True):
        threads.append(
            threading.Thread(
                target=poll_loop,
                daemon=True
            )
        )

    for thread in threads:
        thread.start()

    yield

    stop.set()


app = FastAPI(
    title="Dellivery NDR Rescue",
    version="1.0.0",
    lifespan=lifespan
)

app.mount(
    "/static",
    StaticFiles(directory=STATIC),
    name="static"
)


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=100)
    tms_api_key: str = Field(min_length=1, max_length=500)


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=3000)


class Takeover(BaseModel):
    enabled: bool = True


class ImportBody(BaseModel):
    tms_api_key: Optional[str] = Field(default=None, max_length=500)
    limit: int = Field(default=100, ge=1, le=2000)


class DemoBody(BaseModel):
    tms_api_key: Optional[str] = Field(default=None, max_length=500)
    reason_code: str = "CUSTOMER_NOT_REACHABLE"
    language: str = "en"


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def check_eval():
    if not flag("EVAL_ENABLED"):
        raise HTTPException(404, "Not found")


def require_ops(x_ops_key: Optional[str] = Header(default=None)):
    configured = os.getenv("OPS_KEY", "")

    # Local/demo deployments may intentionally omit a token.
    if configured and not hmac.compare_digest(
        configured,
        x_ops_key or ""
    ):
        raise HTTPException(
            401,
            "Operations access token required"
        )


def get_conv(cid):
    conversation = store.get(cid)

    if not conversation:
        raise HTTPException(404, "Conversation not found")

    return conversation


def public_conv(c):
    return {
        k: c[k]
        for k in (
            "id",
            "awb",
            "brand",
            "reason",
            "language",
            "status",
            "outcome",
            "created",
            "updated",
            "resolved",
            "reminder_sent",
            "takeover"
        )
    }


def reply_json(texts):
    return {
        "messages": [
            {"text": text}
            for text in texts
            if text
        ]
    }


def tms_error(exc):
    return HTTPException(
        503 if exc.retryable else (
            404 if exc.status == 404 else 400
        ),
        "TMS temporarily unavailable"
        if exc.retryable
        else "TMS rejected the request"
    )


# --------------------------------------------------
# PAGES
# --------------------------------------------------

@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


# Google Search Console ownership verification.
# Keep the HTML verification file unchanged in the app directory.

@app.get(
    "/googlecb80a890ba154764.html",
    include_in_schema=False
)
def google_verification():
    verification_file = Path(__file__).with_name(
        "googlecb80a890ba154764.html"
    )

    if not verification_file.is_file():
        raise HTTPException(
            404,
            "Google verification file not found"
        )

    return FileResponse(
        verification_file,
        media_type="text/html"
    )


@app.get("/chat/{cid}", include_in_schema=False)
def chat_page(cid):
    return FileResponse(STATIC / "chat.html")


@app.get("/health")
def health():
    return {
        "status": "ok",
        "eval_enabled": flag("EVAL_ENABLED"),
        "polling_configured": bool(os.getenv("TMS_API_KEY"))
    }


# --------------------------------------------------
# EVALUATOR API
# --------------------------------------------------

@app.post(
    "/api/eval/conversations",
    dependencies=[Depends(check_eval)]
)
def eval_start(body: Start):
    try:
        c = engine.start(
            body.awb,
            body.tms_api_key
        )

    except TMSError as e:
        raise tms_error(e)

    texts = [
        m["text"]
        for m in store.messages(c["id"])
        if m["sender"] == "agent" and m["text"]
    ]

    if c["status"] == "opted_out":
        texts = []

    return {
        "conversation_id": c["id"],
        **reply_json(texts[:1])
    }


@app.post(
    "/api/eval/conversations/{cid}/messages",
    dependencies=[Depends(check_eval)]
)
def eval_message(cid: str, body: Message):
    get_conv(cid)

    return reply_json(
        engine.receive(cid, body.text)
    )


# --------------------------------------------------
# CUSTOMER CHAT API
# --------------------------------------------------

@app.get("/api/chat/{cid}")
def chat_read(cid: str):
    c = get_conv(cid)

    return {
        "conversation": {
            k: c[k]
            for k in (
                "brand",
                "status",
                "language",
                "takeover",
                "outcome"
            )
        },
        "messages": store.messages(cid)
    }


@app.post("/api/chat/{cid}/messages")
def chat_message(cid: str, body: Message):
    get_conv(cid)

    return reply_json(
        engine.receive(cid, body.text)
    )


# --------------------------------------------------
# OPERATIONS API
# --------------------------------------------------

@app.get(
    "/api/ops/conversations",
    dependencies=[Depends(require_ops)]
)
def ops_list(
    status: Optional[str] = None,
    reason: Optional[str] = None,
    language: Optional[str] = None,
    search: Optional[str] = None
):
    rows = store.all()

    if status:
        rows = [
            c for c in rows
            if c["status"] == status
        ]

    if reason:
        rows = [
            c for c in rows
            if c["reason"] == reason
        ]

    if language:
        rows = [
            c for c in rows
            if c["language"] == language
        ]

    if search:
        q = search.casefold()

        rows = [
            c for c in rows
            if q in c["awb"].casefold()
            or q in c["brand"].casefold()
        ]

    return {
        "conversations": [
            public_conv(c)
            for c in rows
        ],
        "sync": poll_status
    }


@app.get(
    "/api/ops/conversations/{cid}",
    dependencies=[Depends(require_ops)]
)
def ops_detail(cid: str):
    c = get_conv(cid)

    return {
        "conversation": public_conv(c),
        "messages": store.messages(cid),
        "timeline": store.timeline(cid)
    }


@app.post(
    "/api/ops/conversations/{cid}/takeover",
    dependencies=[Depends(require_ops)]
)
def ops_takeover(cid: str, body: Takeover):
    get_conv(cid)

    return public_conv(
        engine.takeover(cid, body.enabled)
    )


@app.post(
    "/api/ops/conversations/{cid}/messages",
    dependencies=[Depends(require_ops)]
)
def ops_message(cid: str, body: Message):
    get_conv(cid)

    try:
        return {
            "text": engine.human_message(
                cid,
                body.text
            )
        }

    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get(
    "/api/ops/metrics",
    dependencies=[Depends(require_ops)]
)
def metrics():
    rows = store.all()

    contacted = store.contacted_count()

    completed = [
        c for c in rows
        if c["resolved"] is not None
    ]

    rescued = [
        c for c in completed
        if c["outcome"] in RESCUES
    ]

    mins = sorted(
        (c["resolved"] - c["created"]) / 60
        for c in completed
    )

    median = (
        (mins[len(mins) // 2] + mins[(len(mins) - 1) // 2]) / 2
        if mins
        else 0
    )

    return {
        "contacted": contacted,
        "resolved": len(completed),
        "rescued": len(rescued),
        "rescued_pct": round(
            100 * len(rescued) / contacted,
            1
        ) if contacted else 0,
        "median_minutes": round(median, 2),
        "human_queue": sum(
            c["status"] == "human"
            for c in rows
        ),
        "pending_writes": sum(
            c["status"] == "pending"
            for c in rows
        ),
        "estimated_freight_savings_inr": len(rescued) * 175,
        "estimated_model_cost_inr": 0,
        "estimated_model_cost_per_rescue_inr": (
            0 if rescued else None
        ),
        "outcomes": {
            k: sum(
                c["outcome"] == k
                for c in rows
            )
            for k in (
                "reattempt",
                "address_update",
                "prepaid",
                "rto",
                "opt_out",
                "close_politely",
                "no_reply"
            )
        }
    }


@app.post(
    "/api/ops/import",
    dependencies=[Depends(require_ops)]
)
def ops_import(body: ImportBody):
    key = body.tms_api_key or os.getenv("TMS_API_KEY")

    if not key:
        raise HTTPException(
            400,
            "Provide a sandbox API key"
        )

    try:
        return poll(key, body.limit)

    except TMSError as e:
        raise tms_error(e)


@app.post(
    "/api/ops/demo",
    dependencies=[Depends(require_ops)]
)
def demo(body: DemoBody):
    key = body.tms_api_key or os.getenv("TMS_API_KEY")

    if not key:
        raise HTTPException(
            400,
            "Provide a sandbox API key"
        )

    reasons = {
        "CUSTOMER_NOT_REACHABLE",
        "ADDRESS_ISSUE",
        "COD_NOT_READY",
        "CUSTOMER_REFUSED",
        "FUTURE_DELIVERY_REQUESTED"
    }

    if (
        body.reason_code not in reasons
        or body.language not in {"en", "hi", "hinglish", "ta"}
    ):
        raise HTTPException(
            400,
            "Unsupported reason or language"
        )

    client = TMSClient(key)

    try:
        ndr = client.request(
            "POST",
            "/v1/sandbox/ndr",
            data={
                "reason_code": body.reason_code,
                "language": body.language,
                "customer_name": "Demo Customer"
            },
            idem=stable_key(uuid4().hex, "demo")
        )

        return public_conv(
            engine.create_from_ndr(ndr, key)
        )

    except TMSError as e:
        raise tms_error(e)

    finally:
        client.close()


# --------------------------------------------------
# TMS WEBHOOK
# --------------------------------------------------

@app.post("/api/webhooks/tms")
async def webhook(
    request: Request,
    x_webhook_secret: Optional[str] = Header(default=None)
):
    # Polling is the reliable fallback.
    # Only enable the webhook when a secret is configured.

    expected = os.getenv("WEBHOOK_SECRET")
    key = os.getenv("TMS_API_KEY")

    if (
        not expected
        or not key
        or not hmac.compare_digest(
            expected,
            x_webhook_secret or ""
        )
    ):
        raise HTTPException(
            401,
            "Webhook not authorized"
        )

    data = await request.json()

    if data.get("type", data.get("event")) != "ndr.created":
        return {"accepted": False}

    ndr = data.get("data", data)

    if not ndr.get("ndr_id") or not ndr.get("awb"):
        raise HTTPException(
            400,
            "Missing NDR"
        )

    c = engine.create_from_ndr(ndr, key)

    return {
        "accepted": True,
        "conversation_id": c["id"]
    }
