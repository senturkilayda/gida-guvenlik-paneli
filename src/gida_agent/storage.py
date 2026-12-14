"""SQLite depolama: mükerrer kayıtları uid ile ayıklar, her çalıştırmayı kaydeder."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import pandas as pd

from .schema import Record

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    uid TEXT PRIMARY KEY,
    source TEXT NOT NULL, kind TEXT NOT NULL, published TEXT NOT NULL,
    country TEXT, province TEXT, district TEXT, company TEXT, brand TEXT,
    product TEXT, issue TEXT, product_group TEXT, risk TEXT, notifying_country TEXT,
    lot TEXT, external_id TEXT, category TEXT, url TEXT, extra TEXT,
    first_seen TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_records_published ON records(published);
CREATE INDEX IF NOT EXISTS ix_records_source ON records(source);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started TEXT, source TEXT, ok INTEGER, fetched INTEGER, inserted INTEGER, error TEXT
);
"""
COLS = ["uid", "source", "kind", "published", "country", "province", "district", "company",
        "brand", "product", "issue", "product_group", "risk", "notifying_country", "lot",
        "external_id", "category", "url", "extra"]


def _migrate(con: sqlite3.Connection):
    cols = {r[1] for r in con.execute("PRAGMA table_info(records)")}
    if "removed_from_source" not in cols:
        con.execute("ALTER TABLE records ADD COLUMN removed_from_source INTEGER DEFAULT 0")


@contextmanager
def connect(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        _migrate(con)
        yield con
        con.commit()
    finally:
        con.close()


def upsert(con: sqlite3.Connection, records: list[Record]) -> int:
    """Yeni kayıtları ekler; zaten olanları atlar. Eklenen sayıyı döndürür."""
    now = datetime.now().isoformat(timespec="seconds")
    before = con.total_changes
    rows = []
    for r in records:
        d = r.to_row()
        d["extra"] = json.dumps(d["extra"], ensure_ascii=False)
        rows.append(tuple(d[c] for c in COLS) + (now,))
    con.executemany(
        f"INSERT OR IGNORE INTO records ({','.join(COLS)},first_seen) VALUES ({','.join('?' * (len(COLS) + 1))})",
        rows)
    return con.total_changes - before


def mark_removed_gkd(con, present_uids: set[str]) -> int:
    """Bakanlık listesinde artık bulunmayan kayıtları işaretler; geri gelenleri açar."""
    rows = con.execute("SELECT uid, removed_from_source FROM records WHERE source='TR_GKD'").fetchall()
    changed = 0
    for uid, removed in rows:
        flag = 0 if uid in present_uids else 1
        if (removed or 0) != flag:
            con.execute("UPDATE records SET removed_from_source=? WHERE uid=?", (flag, uid))
            changed += 1
    return changed


def log_run(con, source: str, ok: bool, fetched: int, inserted: int, error: str | None = None):
    con.execute("INSERT INTO runs (started,source,ok,fetched,inserted,error) VALUES (?,?,?,?,?,?)",
                (datetime.now().isoformat(timespec="seconds"), source, int(ok), fetched, inserted, error))


def load(con, start: datetime, end: datetime) -> pd.DataFrame:
    df = pd.read_sql_query("SELECT * FROM records", con)
    if df.empty:
        return df
    if "removed_from_source" in df.columns:
        df = df[df["removed_from_source"].fillna(0) == 0]
    df["published"] = pd.to_datetime(df["published"], utc=True, format="ISO8601").dt.tz_convert(start.tzinfo)
    mask = (df["published"] >= start) & (df["published"] < end)
    return df.loc[mask].sort_values("published", ascending=False).reset_index(drop=True)


def backup(con, backup_dir: Path, keep: int = 8) -> Path:
    """SQLite'ın tutarlı bir kopyasını alır (yazma sırasında da güvenli), en yeni `keep` kopyayı tutar."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"gida_{datetime.now():%Y-%m-%d}.sqlite"
    dst = sqlite3.connect(target)
    try:
        con.backup(dst)
    finally:
        dst.close()
    for old in sorted(backup_dir.glob("gida_*.sqlite"))[:-keep]:
        old.unlink(missing_ok=True)
    return target


def last_runs(con, n: int = 20) -> pd.DataFrame:
    return pd.read_sql_query(f"SELECT * FROM runs ORDER BY id DESC LIMIT {int(n)}", con)
