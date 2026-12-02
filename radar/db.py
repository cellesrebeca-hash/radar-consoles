"""Banco SQLite. No GitHub Actions é persistido como dump SQL em texto (versionável no git)."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from statistics import median

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers(
  key TEXT PRIMARY KEY, source TEXT, store TEXT, seller TEXT, seller_type TEXT, external_id TEXT,
  title TEXT, url TEXT, variant TEXT, storage TEXT, has_disc INTEGER, is_bundle INTEGER,
  price_cash REAL, price_card REAL, installments TEXT, shipping REAL, shipping_note TEXT,
  final_price REAL, coupon TEXT, warranty TEXT, reliability TEXT, reliability_notes TEXT,
  verification TEXT, available INTEGER, status TEXT, flags TEXT,
  first_seen TEXT, last_seen TEXT, last_change TEXT);
CREATE TABLE IF NOT EXISTS price_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, offer_key TEXT, variant TEXT, store TEXT, ts TEXT,
  price_cash REAL, price_card REAL, final_price REAL, available INTEGER);
CREATE INDEX IF NOT EXISTS ix_hist_offer ON price_history(offer_key, ts);
CREATE INDEX IF NOT EXISTS ix_hist_variant ON price_history(variant, ts);
CREATE TABLE IF NOT EXISTS alerts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, offer_key TEXT, ts TEXT, final_price REAL, tier TEXT,
  sent INTEGER, error TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS source_status(
  source TEXT PRIMARY KEY, label TEXT, last_run TEXT, last_ok TEXT, ok INTEGER, error TEXT,
  items INTEGER, accepted INTEGER, duration REAL, interval_min INTEGER);
CREATE TABLE IF NOT EXISTS zoom_products(path TEXT PRIMARY KEY, first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def now() -> datetime:
    return datetime.now(config.BRT).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts) if ts else None


class DB:
    def __init__(self, path=config.DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        fresh = not path.exists()
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        if fresh and config.SQL_DUMP_PATH.exists():
            self.conn.executescript(config.SQL_DUMP_PATH.read_text(encoding="utf-8"))
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---------- utilitários ----------
    def q(self, sql: str, args=()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql: str, args=()):
        return self.conn.execute(sql, args).fetchone()

    def commit(self):
        self.conn.commit()

    def get_meta(self, k: str, default=None):
        r = self.one("SELECT v FROM meta WHERE k=?", (k,))
        return r["v"] if r else default

    def set_meta(self, k: str, v) -> None:
        self.conn.execute("INSERT INTO meta(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                          (k, None if v is None else str(v)))

    def dump_sql(self) -> None:
        """Exporta o banco como SQL determinístico (diffs pequenos no git)."""
        self.commit()
        lines = list(self.conn.iterdump())
        config.SQL_DUMP_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # ---------- agendamento ----------
    def source_due(self, source: str, interval_min: int) -> bool:
        r = self.one("SELECT last_run FROM source_status WHERE source=?", (source,))
        if not r or not r["last_run"]:
            return True
        elapsed = now() - parse(r["last_run"])
        return elapsed >= timedelta(minutes=interval_min - config.SCHEDULE_TOLERANCE_MIN)

    def record_source(self, source: str, label: str, ok: bool, error: str | None, items: int,
                      accepted: int, duration: float, interval_min: int) -> None:
        ts = iso(now())
        self.conn.execute(
            """INSERT INTO source_status(source,label,last_run,last_ok,ok,error,items,accepted,duration,interval_min)
               VALUES(?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source) DO UPDATE SET label=excluded.label, last_run=excluded.last_run,
               last_ok=COALESCE(excluded.last_ok, source_status.last_ok), ok=excluded.ok,
               error=excluded.error, items=excluded.items, accepted=excluded.accepted,
               duration=excluded.duration, interval_min=excluded.interval_min""",
            (source, label, ts, ts if ok else None, int(ok), error, items, accepted, round(duration, 1),
             interval_min))

    # ---------- Zoom ----------
    def save_zoom_products(self, paths: list[str]) -> None:
        ts = iso(now())
        for p in paths:
            self.conn.execute(
                "INSERT INTO zoom_products(path,first_seen,last_seen) VALUES(?,?,?) "
                "ON CONFLICT(path) DO UPDATE SET last_seen=excluded.last_seen", (p, ts, ts))
        # produtos que sumiram da categoria há mais de 7 dias deixam de ser consultados
        cutoff = iso(now() - timedelta(days=7))
        self.conn.execute("DELETE FROM zoom_products WHERE last_seen < ?", (cutoff,))

    def zoom_products(self) -> list[str]:
        return [r["path"] for r in self.q("SELECT path FROM zoom_products ORDER BY path")]

    # ---------- ofertas ----------
    def get_offer(self, key: str):
        return self.one("SELECT * FROM offers WHERE key=?", (key,))

    def upsert_offer(self, o: dict) -> tuple[bool, bool]:
        """Grava a oferta. Retorna (nova, preço_ou_disponibilidade_mudou)."""
        ts = iso(now())
        old = self.get_offer(o["key"])
        changed = (old is None or old["final_price"] != o["final_price"]
                   or old["price_card"] != o["price_card"] or bool(old["available"]) != bool(o["available"]))
        cols = ["key", "source", "store", "seller", "seller_type", "external_id", "title", "url", "variant",
                "storage", "has_disc", "is_bundle", "price_cash", "price_card", "installments", "shipping",
                "shipping_note", "final_price", "coupon", "warranty", "reliability", "reliability_notes",
                "verification", "available", "status", "flags"]
        vals = [o.get(c) for c in cols]
        first_seen = old["first_seen"] if old else ts
        last_change = ts if changed else old["last_change"]
        self.conn.execute(
            f"INSERT OR REPLACE INTO offers({','.join(cols)},first_seen,last_seen,last_change) "
            f"VALUES({','.join('?' * len(cols))},?,?,?)", vals + [first_seen, ts, last_change])
        # histórico: a cada mudança + 1 ponto por dia por oferta (evolução diária)
        today = ts[:10]
        has_today = self.one("SELECT 1 FROM price_history WHERE offer_key=? AND substr(ts,1,10)=?",
                             (o["key"], today))
        if changed or not has_today:
            self.conn.execute(
                "INSERT INTO price_history(offer_key,variant,store,ts,price_cash,price_card,final_price,available)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (o["key"], o["variant"], o["store"], ts, o["price_cash"], o["price_card"], o["final_price"],
                 int(bool(o["available"]))))
        return old is None, changed

    def mark_missing(self, source: str, seen_keys: set[str]) -> int:
        rows = self.q("SELECT key FROM offers WHERE source=? AND status!='indisponível'", (source,))
        n = 0
        for r in rows:
            if r["key"] not in seen_keys:
                self.conn.execute("UPDATE offers SET status='indisponível', available=0, last_change=? WHERE key=?",
                                  (iso(now()), r["key"]))
                n += 1
        return n

    # ---------- histórico ----------
    def previous_price(self, key: str, current: float) -> float | None:
        r = self.one("SELECT final_price FROM price_history WHERE offer_key=? AND final_price!=? "
                     "ORDER BY ts DESC LIMIT 1", (key, current))
        return r["final_price"] if r else None

    def offer_prices_since(self, key: str, days: int) -> list[tuple[str, float]]:
        since = iso(now() - timedelta(days=days))
        return [(r["ts"], r["final_price"]) for r in self.q(
            "SELECT ts, final_price FROM price_history WHERE offer_key=? AND ts>=? AND available=1 ORDER BY ts",
            (key, since))]

    def variant_median(self, variant: str, days: int = 30, exclude_key: str | None = None) -> float | None:
        since = iso(now() - timedelta(days=days))
        vals = [r["final_price"] for r in self.q(
            "SELECT h.final_price FROM price_history h JOIN offers o ON o.key=h.offer_key "
            "WHERE h.variant=? AND h.ts>=? AND h.available=1 AND o.reliability IN ('Alta','Média') "
            "AND h.offer_key IS NOT ?", (variant, since, exclude_key))]
        return median(vals) if vals else None

    # ---------- alertas ----------
    def last_alert(self, key: str):
        return self.one("SELECT * FROM alerts WHERE offer_key=? ORDER BY id DESC LIMIT 1", (key,))

    def mark_alert_sent(self, alert_id: int, message: str) -> None:
        self.conn.execute("UPDATE alerts SET sent=1, error=NULL, message=?, ts=? WHERE id=?",
                          (message, iso(now()), alert_id))

    def record_alert(self, key: str, price: float, tier: str, sent: bool, error: str | None, message: str):
        self.conn.execute("INSERT INTO alerts(offer_key,ts,final_price,tier,sent,error,message) VALUES(?,?,?,?,?,?,?)",
                          (key, iso(now()), price, tier, int(sent), error, message))
