import json
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import date, datetime, timezone

from domain import Problem, advance, amount, quote, reply
from specialists import route, summary

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses(
 id INTEGER PRIMARY KEY, user TEXT NOT NULL, booked TEXT NOT NULL,
 category TEXT NOT NULL, inr TEXT NOT NULL, token TEXT UNIQUE NOT NULL);

CREATE TABLE IF NOT EXISTS plans(
 id INTEGER PRIMARY KEY, user TEXT, inr TEXT, frequency TEXT, anchor INTEGER,
 due TEXT, state TEXT CHECK(state IN ('active','paused','cancelled')));
CREATE UNIQUE INDEX IF NOT EXISTS live_terms ON plans(user,inr,frequency,anchor)
 WHERE state!='cancelled';
CREATE TABLE IF NOT EXISTS orders(
 id INTEGER PRIMARY KEY, user TEXT, token TEXT UNIQUE, plan INTEGER,
 due TEXT, booked TEXT, inr TEXT, rate_inr TEXT, grams TEXT, UNIQUE(plan,due));
CREATE TABLE IF NOT EXISTS pending(user TEXT PRIMARY KEY, token TEXT, expires INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, at TEXT, user TEXT, day TEXT, request TEXT, input TEXT,
 status INTEGER, output TEXT, replay INTEGER);
CREATE INDEX IF NOT EXISTS history ON events(user, request, status);
"""


class Engine:
    def __init__(self, path, clock, source):
        self.path, self.clock, self.source = path, clock, source
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def price(self, value):
        try:
            rate = amount(self.source().strip())
        except (Problem, OSError, UnicodeError):
            raise Problem("Price unavailable. No purchase recorded. Retry later.", 503)
        return quote(amount(value), rate)

    @staticmethod
    def audit(db, user, day, key, body, status, result, replay=False):
        db.execute("INSERT INTO events VALUES(NULL,?,?,?,?,?,?,?,?)", (
            datetime.now(timezone.utc).isoformat(), user, str(day), key, body, status,
            json.dumps(result, ensure_ascii=False), replay))

    def request(self, user, key, message):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            day = self.clock()
            old = db.execute("SELECT * FROM events WHERE user=? AND request=? AND status=200 AND replay=0",
                             (user, key)).fetchone()
            db.execute("SAVEPOINT operation")
            try:
                if old:
                    if old["input"] != message:
                        raise Problem("Key already used for a different message.", 409)
                    result = json.loads(old["output"])
                else:
                    result = self.chat(db, user, day, message)
                    result.setdefault("specialist", "gold")
                status = 200
            except Problem as e:
                db.execute("ROLLBACK TO operation")
                status, result = e.status, reply("error", str(e))
            self.audit(db, user, day, key, message, status, result, bool(old and status == 200))
            return status, result

    def read(self, user, view):
        with closing(self.connect()) as db:
            if view == "trace":
                rows = db.execute("SELECT * FROM events WHERE user=? ORDER BY seq", (user,))
                return [dict(dict(r), output=json.loads(r["output"])) for r in rows]
            table = {"expenses": "expenses", "ledger": "orders", "plans": "plans"}[view]
            return [dict(r) for r in db.execute(f"SELECT * FROM {table} WHERE user=? ORDER BY id", (user,))]

    @staticmethod
    def book(db, user, day, price, token=None, plan=None, due=None):
        order = db.execute("INSERT INTO orders VALUES(NULL,?,?,?,?,?,?,?,?)",
                           (user, token, plan, due, str(day), price["inr"], price["rate_inr"], price["grams"]))
        return reply("receipt", f"Simulated purchase #{order.lastrowid} recorded.",
                     order=order.lastrowid, plan=plan, due=due, **price)

    def chat(self, db, user, day, message):
        if not isinstance(message, str) or not 1 <= len(message.strip()) <= 1000:
            raise Problem("Send 1–1000 characters.")
        text = message.lower().strip()
        if text.startswith("confirm"):
            pending = db.execute("SELECT * FROM pending WHERE user=?", (user,)).fetchone()
            if not pending or text != "confirm "+pending["token"] or time.time() >= pending["expires"]:
                raise Problem("Use the current confirmation code within five minutes or request a new preview.", 409)
            data = json.loads(pending["data"])
            db.execute("DELETE FROM pending WHERE user=?", (user,))
            return self.confirm(db, user, day, data, pending["token"])
        db.execute("DELETE FROM pending WHERE user=?", (user,))
        if text in ("cancel", "never mind", "nevermind", "discard"):
            return reply("discard", "Preview cleared. Existing SIPs are unchanged.")
        specialist, data = route(message, day)
        kind = data["intent"]
        if "reply" in data:
            return dict(data, specialist=specialist)
        if kind in ("plans", "ledger"):
            return reply(kind, "Here are your records.", items=self.read(user, kind))
        if kind == "summary":
            return dict(summary(db, user, data), specialist=specialist)
        if kind == "expense":
            note = f"Record ₹{data['inr']} for {data['category']} on {data['booked']}?"
        elif kind in ("buy", "quote"):
            price = self.price(data["inr"])
            note = f"₹{price['inr']} buys {price['grams']} g at ₹{price['rate_inr']}/g."
            if kind == "quote":
                if data.get("rate_only"):
                    note = f"Demo rate ₹{price['rate_inr']}/g."
                    price = {"rate_inr": price["rate_inr"]}
                return reply(kind, note+" For a preview, say 'buy gold for ₹500'.", **price)
            data.update(price)
        elif kind == "sip":
            note = f"₹{data['inr']} {data['frequency']} from {data['due']} at each run's rate."
            if data["anchor"]:
                note += f" Day {data['anchor']} or month end if shorter."
            if self.match(db, user, data):
                raise Problem("A matching SIP already exists. Check /plans.", 409)
        elif kind == "manage":
            plans = [p for p in self.read(user, "plans") if p["state"] != "cancelled"
                   and (data["id"] is None or str(p["id"]) == data["id"])]
            if not plans:
                return reply("missing", "No matching active or paused SIP.")
            if len(plans) > 1:
                return reply("clarify", "Which SIP? Include its ID.", items=plans)
            p = plans[0]
            data["id"] = p["id"]
            note = f"{data['action'].capitalize()} SIP #{p['id']} (₹{p['inr']} {p['frequency']})?"
        else:
            raise Problem("Unknown request.")
        token = secrets.token_hex(6)
        db.execute("INSERT INTO pending VALUES(?,?,?,?)", (user, token, int(time.time())+300, json.dumps(data)))
        return reply("preview", note+" To proceed in simulation, send 'confirm "+token+"' within 5 minutes.",
                     confirm="confirm "+token, details=data, specialist=specialist)

    @staticmethod
    def match(db, user, d):
        return db.execute("""SELECT id FROM plans WHERE user=? AND inr=? AND frequency=?
            AND anchor=? AND state!='cancelled'""",
            (user, d["inr"], d["frequency"], d["anchor"])).fetchone()

    def confirm(self, db, user, day, d, token):
        if d["intent"] == "expense":
            row = db.execute("INSERT INTO expenses VALUES(NULL,?,?,?,?,?)",
                             (user, d["booked"], d["category"], d["inr"], token))
            return reply("recorded", f"Recorded ₹{d['inr']} for {d['category']}.",
                         specialist="expenses", expense_id=row.lastrowid)
        if d["intent"] == "buy":
            price = self.price(d["inr"])
            if price["rate_inr"] != d["rate_inr"]:
                raise Problem("Rate changed. Request a fresh preview.", 409)
            return self.book(db, user, day, price, token)
        if d["intent"] == "sip":
            if d["due"] < str(day) or self.match(db, user, d):
                raise Problem("Start has passed or SIP exists. Check /plans.", 409)
            plan = db.execute("INSERT INTO plans VALUES(NULL,?,?,?,?,?,'active')",
                            (user, d["inr"], d["frequency"], d["anchor"], d["due"])).lastrowid
            return reply("created", f"SIP #{plan} created.", plan=plan, **{k: v for k, v in d.items() if k != "intent"})
        p = db.execute("SELECT * FROM plans WHERE user=? AND id=?", (user, d["id"])).fetchone()
        state = {"pause": "paused", "cancel": "cancelled", "resume": "active"}[d["action"]]
        if p["state"] == "cancelled" or p["state"] == state:
            raise Problem("Plan already "+p["state"], 409)
        due = date.fromisoformat(p["due"])
        if state == "active":
            while due < day:
                due = advance(due, p["frequency"], p["anchor"])
        db.execute("UPDATE plans SET state=?,due=? WHERE id=?", (state, str(due), p["id"]))
        return reply("updated", f"SIP #{p['id']} is {state}.", plan=p["id"], state=state, due=str(due))

    def tick(self):
        """One due date per plan per sweep. Recheck under the writer lock."""
        with closing(self.connect()) as db:
            today = self.clock()
            ids = db.execute("SELECT id FROM plans WHERE state='active' AND due<=? ORDER BY id", (str(today),)).fetchall()
            for row in ids:
                with db:
                    db.execute("BEGIN IMMEDIATE")
                    p = db.execute("SELECT * FROM plans WHERE id=? AND state='active' AND due<=?",
                                 (row["id"], str(today))).fetchone()
                    if not p:
                        continue
                    key = f"sip/{p['id']}/{p['due']}"
                    try:
                        price = self.price(p["inr"])
                        result = self.book(db, p["user"], today, price, plan=p["id"], due=p["due"])
                        following = advance(date.fromisoformat(p["due"]), p["frequency"], p["anchor"])
                        db.execute("UPDATE plans SET due=? WHERE id=?", (str(following), p["id"]))
                        result["next_due"] = str(following)
                        status = 200
                    except Problem as e:
                        status, result = e.status, reply("deferred", str(e), inr=p["inr"])
                    self.audit(db, p["user"], today, key, "scheduler", status, result)
