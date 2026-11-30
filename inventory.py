
"""Inventory rules and SQLite storage. Weights are stored as whole grams."""
import csv
import io
import sqlite3
import time
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from pathlib import Path

STALE_MS = 120_000
STATIONS = (
    ("FT-01", "FLOUR", "Flour", 1500, 6000, 4200),
    ("FT-02", "RICE", "Rice", 1500, 5000, 1100),
    ("FT-03", "LENTILS", "Lentils", 800, 4000, 2600),
    ("FT-04", "SUGAR", "Sugar", 1200, 5000, 3600),
    ("FT-05", "SALT", "Salt", 500, 2000, 1700),
)
WASTE_REASONS = ("Spoilage", "Prep trim", "Spill", "Damage", "Other")


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def now_ms():
    return time.time_ns() // 1_000_000


def grams(value, label, *, minimum=0, maximum=10_000):
    if type(value) not in (float, int, str) or len(str(value)) > 24:
        raise Problem(f"Enter a number for {label}.")
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not minimum / Decimal(1000) <= amount <= maximum / Decimal(1000):
            raise Problem(f"{label.capitalize()} must be between {minimum / 1000:g} and {maximum / 1000:g} kg.")
        if amount and abs(amount) < Decimal("0.001"):
            raise Problem(f"Use at most three decimal places for {label}.")
        scaled = amount * 1000
        if scaled != scaled.to_integral_value():
            raise Problem(f"Use at most three decimal places for {label}.")
        return int(scaled)
    except InvalidOperation:
        raise Problem(f"Enter a number for {label}.") from None


def text_field(value, label, limit, *, required=True):
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise Problem(f"Check {label} (up to {limit} characters).")
    return value.strip()


def clock_value(value):
    if type(value) is not int or not 0 <= value <= 253402300799999:
        raise Problem("Use a UTC timestamp in whole milliseconds.")
    return value


class Inventory:
    def __init__(self, db_path, clock=now_ms):
        self.path = Path(db_path)
        self.clock = clock
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript("""
                CREATE TABLE IF NOT EXISTS stations (
                    device_id TEXT PRIMARY KEY, ingredient_id TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL, threshold_g INTEGER NOT NULL, target_g INTEGER NOT NULL,
                    threshold_since INTEGER NOT NULL DEFAULT -1);
                CREATE TABLE IF NOT EXISTS readings (
                    device_id TEXT NOT NULL REFERENCES stations, at INTEGER NOT NULL,
                    status TEXT NOT NULL, net_g INTEGER, PRIMARY KEY(device_id, at));
                CREATE INDEX IF NOT EXISTS valid_readings ON readings(device_id, status, at);
                CREATE TABLE IF NOT EXISTS entries (
                    request_id TEXT PRIMARY KEY, device_id TEXT NOT NULL REFERENCES stations,
                    kind TEXT NOT NULL, amount_g INTEGER NOT NULL, reason TEXT NOT NULL,
                    note TEXT NOT NULL, author TEXT NOT NULL, at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS decisions (
                    device_id TEXT PRIMARY KEY REFERENCES stations, basis_at INTEGER NOT NULL,
                    target_g INTEGER NOT NULL, choice TEXT NOT NULL, author TEXT NOT NULL,
                    decided_at INTEGER NOT NULL);
            """)
            con.execute("BEGIN IMMEDIATE")
            if not con.execute("SELECT 1 FROM stations LIMIT 1").fetchone():
                self._seed(con)

    @contextmanager
    def db(self, write=False):
        con = sqlite3.connect(self.path, timeout=8)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                con.execute("BEGIN IMMEDIATE")
            yield con
            con.commit()
        finally:
            con.close()

    def _seed(self, con):
        now = self.clock()
        for device, ingredient, name, threshold, target, weight in STATIONS:
            con.execute("INSERT INTO stations VALUES (?, ?, ?, ?, ?, -1)",
                        (device, ingredient, name, threshold, target))
            age = 155_000 if ingredient == "LENTILS" else 5_000
            if ingredient == "RICE":
                con.execute("INSERT INTO readings VALUES (?, ?, 'valid', ?)",
                            (device, now - age - 8_000, weight + 100))
            con.execute("INSERT INTO readings VALUES (?, ?, 'valid', ?)", (device, now - age, weight))
        for device, amount, reason, offset in (("FT-01", 180, "Spill", 330_000),
                                                ("FT-03", 260, "Prep trim", 270_000)):
            con.execute("INSERT INTO entries VALUES (?, ?, 'waste', ?, ?, '', 'Demo seed', ?)",
                        (f"seed-{device}", device, amount, reason, now - offset))

    @staticmethod
    def _station(con, device):
        if not isinstance(device, str):
            raise Problem("Choose a station.")
        row = con.execute("SELECT * FROM stations WHERE device_id=?", (device,)).fetchone()
        if row is None:
            raise Problem("Station was not found.", 404)
        return row

    def _view(self, con, station, now):
        device = station["device_id"]
        rows = con.execute("SELECT at, status, net_g FROM readings WHERE device_id=? ORDER BY at DESC LIMIT 5",
                           (device,)).fetchall()
        valid = con.execute("SELECT at, net_g FROM readings WHERE device_id=? AND status='valid' ORDER BY at DESC LIMIT 1",
                            (device,)).fetchone()
        latest = rows[0] if rows else None
        stale = not latest or now - latest["at"] >= STALE_MS
        usable = bool(latest and latest["status"] == "valid" and not stale)
        low_count = 0
        if usable:
            for r in rows[:2]:
                if (r["status"] != "valid" or r["net_g"] >= station["threshold_g"]
                        or r["at"] <= station["threshold_since"]
                        or latest["at"] - r["at"] >= STALE_MS):
                    break
                low_count += 1
        if stale:
            state = "stale"
        elif not usable:
            state = "invalid"
        elif not low_count and valid["net_g"] < station["threshold_g"]:
            state = "awaiting"
        else:
            state = ("normal", "pending", "low")[low_count]
        gap = max(0, station["target_g"] - valid["net_g"]) if usable else None
        decision = None
        if gap:
            d = con.execute("SELECT choice, author, decided_at FROM decisions WHERE device_id=? AND basis_at=? AND target_g=?",
                            (device, valid["at"], station["target_g"])).fetchone()
            if d:
                decision = dict(d)
        return {
            "device_id": device, "ingredient_id": station["ingredient_id"], "name": station["name"],
            "threshold_kg": station["threshold_g"] / 1000, "target_kg": station["target_g"] / 1000,
            "net_kg": valid["net_g"] / 1000 if valid else None, "last_valid_at": valid["at"] if valid else None,
            "last_seen_at": latest["at"] if latest else None, "reading_status": latest["status"] if latest else None,
            "state": state, "low_count": low_count, "stale": bool(stale),
            "recommended_kg": gap / 1000 if gap is not None else None, "decision": decision,
            "readings": [{"at": r["at"], "status": r["status"],
                          "net_kg": r["net_g"] / 1000 if r["net_g"] is not None else None} for r in rows],
        }

    @staticmethod
    def _waste(con):
        rows = con.execute("""
            SELECT s.ingredient_id, s.name, e.reason, COUNT(*) AS entry_count, SUM(e.amount_g) AS total_g
            FROM entries e JOIN stations s USING (device_id) WHERE e.kind='waste'
            GROUP BY s.ingredient_id, e.reason ORDER BY s.name, e.reason
        """)
        return [{"ingredient_id": r["ingredient_id"], "ingredient": r["name"], "reason": r["reason"],
                 "entry_count": r["entry_count"], "weight_kg": r["total_g"] / 1000} for r in rows]

    def dashboard(self):
        with self.db() as con:
            con.execute("BEGIN")
            now = self.clock()
            stations = [self._view(con, s, now) for s in con.execute("SELECT * FROM stations ORDER BY device_id")]
            rows = con.execute("""
                SELECT s.name AS ingredient, e.kind, e.reason, e.note, e.author, e.at, e.amount_g
                FROM entries e JOIN stations s USING(device_id) ORDER BY e.at DESC, e.rowid DESC LIMIT 100
            """)
            entries = [{"ingredient": r["ingredient"], "kind": r["kind"], "reason": r["reason"],
                        "note": r["note"], "author": r["author"], "at": r["at"],
                        "quantity_kg": r["amount_g"] / 1000} for r in rows]
            return {"as_of": now, "stations": stations, "entries": entries, "waste": self._waste(con)}

    def record_reading(self, data):
        status = data.get("status")
        if status not in ("valid", "invalid"):
            raise Problem("Reading status must be valid or invalid.")
        weight = None
        if status == "valid":
            weight = grams(data.get("net_kg"), "net weight")
        elif data.get("net_kg") is not None:
            raise Problem("Leave net weight empty for an invalid reading.")
        with self.db(write=True) as con:
            s = self._station(con, data.get("device_id"))
            if data.get("ingredient_id") != s["ingredient_id"]:
                raise Problem("The ingredient ID does not match this device.")
            now = self.clock()
            at = clock_value(data.get("at", now))
            if at > now:
                raise Problem("The reading time is in the future.")
            device = s["device_id"]
            old = con.execute("SELECT status, net_g FROM readings WHERE device_id=? AND at=?", (device, at)).fetchone()
            if old and tuple(old) == (status, weight):
                return {"duplicate": True, "at": at}
            last = con.execute("SELECT MAX(at) FROM readings WHERE device_id=?", (device,)).fetchone()[0]
            if last is not None and at <= last:
                raise Problem("This timestamp is older than, or conflicts with, a stored reading.", 409)
            con.execute("INSERT INTO readings VALUES (?, ?, ?, ?)", (device, at, status, weight))
            return {"duplicate": False, "at": at}

    def settings(self, data):
        threshold = grams(data.get("threshold_kg"), "threshold")
        target = grams(data.get("target_kg"), "target")
        if threshold > target:
            raise Problem("The target must be at least the low-stock threshold.")
        with self.db(write=True) as con:
            s = self._station(con, data.get("device_id"))
            if s["threshold_g"] != threshold:
                last = con.execute("SELECT COALESCE(MAX(at),-1) FROM readings WHERE device_id=?", (s["device_id"],)).fetchone()[0]
                con.execute("UPDATE stations SET threshold_since=? WHERE device_id=?", (last, s["device_id"]))
            if s["target_g"] != target:
                con.execute("DELETE FROM decisions WHERE device_id=?", (s["device_id"],))
            con.execute("UPDATE stations SET threshold_g=?, target_g=? WHERE device_id=?", (threshold, target, s["device_id"]))
        return {"updated": True}

    def decide(self, data, author):
        choice = data.get("choice")
        if choice not in ("acknowledged", "dismissed"):
            raise Problem("Choose acknowledgement or dismissal.")
        with self.db(write=True) as con:
            s = self._station(con, data.get("device_id"))
            now = self.clock()
            view = self._view(con, s, now)
            if (not view["recommended_kg"] or clock_value(data.get("basis_at")) != view["last_valid_at"]
                    or grams(data.get("target_kg"), "target") != s["target_g"]):
                raise Problem("The recommendation has changed or is unavailable. Reopen the station.", 409)
            con.execute("INSERT OR REPLACE INTO decisions VALUES (?, ?, ?, ?, ?, ?)",
                        (s["device_id"], view["last_valid_at"], s["target_g"], choice, author, now))
        return {"choice": choice}

    def log(self, data, author):
        kind = data.get("kind")
        if kind not in ("delivery", "waste", "correction"):
            raise Problem("Choose delivery, waste, or correction.")
        amount = grams(data.get("quantity_kg"), "entry quantity",
                       minimum=-1_000_000 if kind == "correction" else 1, maximum=1_000_000)
        if amount == 0:
            raise Problem("A correction needs a nonzero quantity.")
        reason = text_field(data.get("reason", ""), "reason", 100, required=kind != "delivery")
        if kind == "waste" and reason not in WASTE_REASONS:
            raise Problem("Select a waste reason.")
        note = text_field(data.get("note", ""), "note", 240, required=False)
        key = text_field(data.get("request_id"), "entry request ID", 80)
        with self.db(write=True) as con:
            s = self._station(con, data.get("device_id"))
            fields = (s["device_id"], kind, amount, reason, note, author)
            old = con.execute("SELECT device_id,kind,amount_g,reason,note,author FROM entries WHERE request_id=?", (key,)).fetchone()
            if old:
                if tuple(old) != fields:
                    raise Problem("This entry ID was already used for a different entry.", 409)
                return {"duplicate": True}
            con.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)", (key, *fields, self.clock()))
        return {"duplicate": False}

    def waste_csv(self):
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(("ingredient_id", "ingredient", "reason", "entries", "waste_kg"))
        with self.db() as con:
            for r in self._waste(con):
                writer.writerow((r["ingredient_id"], r["ingredient"], r["reason"], r["entry_count"],
                                 format(r["weight_kg"], ".3f")))
        return output.getvalue()
