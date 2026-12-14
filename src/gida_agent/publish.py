"""Web paneli için herkese açık veri dışa aktarımı.

Panel veritabanını değil, buradaki sıkıştırılmış CSV'yi okur:
    public/records.csv.gz   kayıtlar
    public/meta.json        güncelleme zamanı, kaynak bazında sayılar, son Bakanlık duyurusu

Kişisel veri notu: Bakanlık bir kaydı listeden kaldırdığında, bir sonraki
toplamada o kayıt `removed_from_source` olarak işaretlenir ve burada dışa
aktarılmaz (bkz. storage.mark_removed_gkd).
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

TZ = ZoneInfo("Europe/Istanbul")
PUBLIC_COLS = ["published", "source", "kind", "country", "province", "district", "company", "brand",
               "product", "issue", "product_group", "category", "risk", "notifying_country", "lot", "url"]


def export(con, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_sql_query("SELECT * FROM records", con)
    if "removed_from_source" in df.columns:
        df = df[df["removed_from_source"].fillna(0) == 0]
    df = df[PUBLIC_COLS].sort_values("published", ascending=False)
    df.to_csv(out_dir / "records.csv.gz", index=False, compression="gzip")
    gkd = df[df.source == "TR_GKD"]
    meta = {
        "generated": datetime.now(TZ).isoformat(timespec="minutes"),
        "counts": df.source.value_counts().to_dict(),
        "tr_son_duyuru": gkd.published.max() if not gkd.empty else None,
        "runs": pd.read_sql_query(
            "SELECT source, MAX(started) AS last_ok FROM runs WHERE ok=1 GROUP BY source", con
        ).set_index("source")["last_ok"].to_dict(),
        "last_status": {
            src: {"started": started, "ok": bool(ok), "message": err}
            for src, started, ok, err in con.execute(
                "SELECT r.source, r.started, r.ok, r.error FROM runs r "
                "JOIN (SELECT source, MAX(id) AS id FROM runs GROUP BY source) m ON r.id = m.id")
        },
    }
    (out_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), "utf-8")
    return meta
