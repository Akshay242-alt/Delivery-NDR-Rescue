
"""SQLite durable conversation snapshots, message history and write-ahead outbox.

Local development: data/rescue.sqlite3
Vercel demo: /tmp/rescue.sqlite3

NOTE: Vercel /tmp storage is temporary and is not suitable for
production customer data.
"""

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4


def now():
    return time.time()


class Store:
    def __init__(self, path=None):
        default_path = (
            "/tmp/rescue.sqlite3"
            if os.getenv("VERCEL")
            else "data/rescue.sqlite3"
        )

        self.path = path or os.getenv("DB_PATH", default_path)

        Path(self.path).parent.mkdir(parents=True, exist_ok=True)

        with self.connect() as c:
            c.executescript("""
                PRAGMA journal_mode=WAL;

                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    tenant TEXT NOT NULL,
                    ndr_id TEXT NOT NULL,
                    awb TEXT NOT NULL,
                    api_key TEXT NOT NULL,
                    brand TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    language TEXT NOT NULL,
                    contact_ref TEXT,
                    city TEXT,
                    state TEXT NOT NULL,
                    status TEXT NOT NULL,
                    outcome TEXT,
                    draft TEXT NOT NULL,
                    created REAL NOT NULL,
                    updated REAL NOT NULL,
                    resolved REAL,
                    last_customer REAL,
                    reminder_sent INTEGER DEFAULT 0,
                    takeover INTEGER DEFAULT 0,
                    UNIQUE(tenant, ndr_id)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    text TEXT NOT NULL,
                    created REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS timeline (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    event TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    created REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS outbox (
                    idempotency_key TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created REAL NOT NULL,
                    attempts INTEGER DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS blocked_contacts (
                    tenant TEXT NOT NULL,
                    contact_ref TEXT NOT NULL,
                    created REAL NOT NULL,
                    PRIMARY KEY(tenant, contact_ref)
                );

                CREATE INDEX IF NOT EXISTS msg_conv
                ON messages(conversation_id, id);

                CREATE INDEX IF NOT EXISTS timeline_conv
                ON timeline(conversation_id, id);
            """)

            columns = {
                r["name"]
                for r in c.execute("PRAGMA table_info(conversations)")
            }

            if "contact_ref" not in columns:
                c.execute(
                    "ALTER TABLE conversations ADD COLUMN contact_ref TEXT"
                )

        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.path, timeout=20)
        c.row_factory = sqlite3.Row

        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    @staticmethod
    def decode(row):
        if not row:
            return None

        d = dict(row)
        d["draft"] = json.loads(d["draft"])
        return d

    def get(self, cid):
        with self.connect() as c:
            return self.decode(
                c.execute(
                    "SELECT * FROM conversations WHERE id=?",
                    (cid,)
                ).fetchone()
            )

    def find(self, tenant, ndr_id):
        with self.connect() as c:
            return self.decode(
                c.execute(
                    "SELECT * FROM conversations WHERE tenant=? AND ndr_id=?",
                    (tenant, ndr_id)
                ).fetchone()
            )

    def find_awb(self, tenant, awb):
        with self.connect() as c:
            return self.decode(
                c.execute(
                    """SELECT * FROM conversations
                    WHERE tenant=? AND awb=?
                    ORDER BY created DESC LIMIT 1""",
                    (tenant, awb)
                ).fetchone()
            )

    def create(self, tenant, key, ndr, lang, initial, contact_ref=None):
        cid = uuid4().hex
        t = now()

        with self.connect() as c:
            result = c.execute(
                """INSERT OR IGNORE INTO conversations
                (id,tenant,ndr_id,awb,api_key,brand,reason,language,
                 contact_ref,city,state,status,draft,created,updated)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    cid,
                    tenant,
                    ndr["ndr_id"],
                    ndr["awb"],
                    key,
                    ndr.get("brand", ""),
                    ndr.get("reason_code", ""),
                    lang,
                    contact_ref,
                    ndr.get("address", {}).get("city", ""),
                    "collect",
                    "active",
                    "{}",
                    t,
                    t
                )
            )

            if result.rowcount:
                c.execute(
                    """INSERT INTO timeline
                    (conversation_id,event,detail,created)
                    VALUES(?,?,?,?)""",
                    (cid, "ndr_received", ndr.get("reason_code", ""), t)
                )

                if initial:
                    c.execute(
                        """INSERT INTO messages
                        (conversation_id,sender,text,created)
                        VALUES(?,?,?,?)""",
                        (cid, "agent", initial, t)
                    )

                    c.execute(
                        """INSERT INTO timeline
                        (conversation_id,event,detail,created)
                        VALUES(?,?,?,?)""",
                        (cid, "customer_contacted", "Chat opened", t)
                    )
            else:
                cid = c.execute(
                    """SELECT id FROM conversations
                    WHERE tenant=? AND ndr_id=?""",
                    (tenant, ndr["ndr_id"])
                ).fetchone()["id"]

        return self.get(cid)

    def block_contact(self, tenant, contact_ref):
        if contact_ref:
            with self.connect() as c:
                c.execute(
                    "INSERT OR IGNORE INTO blocked_contacts VALUES(?,?,?)",
                    (tenant, contact_ref, now())
                )

    def blocked(self, tenant, contact_ref):
        if not contact_ref:
            return False

        with self.connect() as c:
            return bool(
                c.execute(
                    """SELECT 1 FROM blocked_contacts
                    WHERE tenant=? AND contact_ref=?""",
                    (tenant, contact_ref)
                ).fetchone()
            )

    def contacted_count(self):
        with self.connect() as c:
            return c.execute(
                """SELECT COUNT(DISTINCT conversation_id)
                FROM timeline WHERE event='customer_contacted'"""
            ).fetchone()[0]

    def change(self, cid, **fields):
        allowed = {
            "state",
            "status",
            "outcome",
            "draft",
            "language",
            "resolved",
            "last_customer",
            "reminder_sent",
            "takeover"
        }

        assert fields.keys() <= allowed

        if "draft" in fields:
            fields["draft"] = json.dumps(
                fields["draft"],
                ensure_ascii=False
            )

        fields["updated"] = now()

        with self.connect() as c:
            c.execute(
                "UPDATE conversations SET "
                + ",".join(f"{k}=?" for k in fields)
                + " WHERE id=?",
                (*fields.values(), cid)
            )

    def event(self, cid, event, detail=""):
        # Detail must be metadata only, never raw messages or address.
        with self.connect() as c:
            c.execute(
                """INSERT INTO timeline
                (conversation_id,event,detail,created)
                VALUES(?,?,?,?)""",
                (cid, event, detail, now())
            )

    def message(self, cid, sender, text):
        # Full chat only in access-controlled private DB.
        # Never write messages to application logs.
        with self.connect() as c:
            c.execute(
                """INSERT INTO messages
                (conversation_id,sender,text,created)
                VALUES(?,?,?,?)""",
                (cid, sender, text, now())
            )

            c.execute(
                """INSERT INTO timeline
                (conversation_id,event,detail,created)
                VALUES(?,?,?,?)""",
                (cid, f"{sender}_message", "Message recorded", now())
            )

    def messages(self, cid):
        with self.connect() as c:
            return [
                dict(x)
                for x in c.execute(
                    """SELECT sender,text,created FROM messages
                    WHERE conversation_id=? ORDER BY id""",
                    (cid,)
                )
            ]

    def timeline(self, cid):
        with self.connect() as c:
            return [
                dict(x)
                for x in c.execute(
                    """SELECT event,detail,created FROM timeline
                    WHERE conversation_id=? ORDER BY id""",
                    (cid,)
                )
            ]

    def all(self):
        with self.connect() as c:
            return [
                self.decode(x)
                for x in c.execute(
                    "SELECT * FROM conversations ORDER BY updated DESC"
                )
            ]

    def enqueue(self, cid, action, payload, key):
        with self.connect() as c:
            c.execute(
                """INSERT OR IGNORE INTO outbox
                VALUES(?,?,?,?,?,?,0)""",
                (
                    key,
                    cid,
                    action,
                    json.dumps(payload, ensure_ascii=False),
                    "pending",
                    now()
                )
            )

            c.execute(
                """UPDATE conversations
                SET state='writing',updated=? WHERE id=?""",
                (now(), cid)
            )

            row = c.execute(
                "SELECT * FROM outbox WHERE idempotency_key=?",
                (key,)
            ).fetchone()

            return dict(row)

    def pending(self, cid=None):
        with self.connect() as c:
            if cid:
                rows = c.execute(
                    """SELECT * FROM outbox
                    WHERE status='pending' AND conversation_id=?
                    ORDER BY created""",
                    (cid,)
                )
            else:
                rows = c.execute(
                    """SELECT * FROM outbox
                    WHERE status='pending' ORDER BY created"""
                )

            return [dict(x) for x in rows]

    def outbox_result(self, key, status):
        with self.connect() as c:
            c.execute(
                """UPDATE outbox SET status=?,
                attempts=attempts+1 WHERE idempotency_key=?""",
                (status, key)
            )

    def finish(self, cid, key, outcome, status, text):
        # Atomic local commit after a remote write.
        t = now()

        with self.connect() as c:
            c.execute(
                """UPDATE outbox SET status='done',
                attempts=attempts+1 WHERE idempotency_key=?""",
                (key,)
            )

            c.execute(
                """UPDATE conversations
                SET status=?,state='closed',outcome=?,resolved=?,
                updated=?,draft='{}' WHERE id=?""",
                (status, outcome, t, t, cid)
            )

            c.execute(
                """INSERT INTO messages
                (conversation_id,sender,text,created)
                VALUES(?,?,?,?)""",
                (cid, "agent", text, t)
            )

            c.execute(
                """INSERT INTO timeline
                (conversation_id,event,detail,created)
                VALUES(?,?,?,?)""",
                (cid, "tms_write_succeeded", outcome, t)
            )
