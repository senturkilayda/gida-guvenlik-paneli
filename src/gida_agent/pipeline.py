"""Toplama hattı: kaynaklar -> sınıflandırma -> SQLite.

Her kaynak birbirinden bağımsız çalışır; biri hata verirse diğerleri devam eder
ve hata `runs` tablosuna yazılır.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import shutil
from pathlib import Path

from . import http, storage
from .classify import categorize
from .collectors import COLLECTORS

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Istanbul")
OVERLAP_DAYS = 3        # günlük çalışmada geriye bakış (geç yayınlanan kayıtlar için)
BACKFILL_DAYS = 62      # kaynak için ilk çalıştırmada geriye bakış
MIN_GKD_RATIO = 0.5     # Bakanlık listesi aktif kayıtların yarısından azına düşerse kaldırma yapılmaz
RAW_KEEP_DAYS = 90      # ham yanıt arşivinin saklanma süresi


def _since_for(con, source: str) -> datetime | None:
    if source == "TR_GKD":
        return None
    has = con.execute("SELECT 1 FROM records WHERE source=? LIMIT 1", (source,)).fetchone()
    now = datetime.now(TZ)
    if has:
        return now - timedelta(days=OVERLAP_DAYS)
    if source == "TR_GKD":
        return None     # listeler küçük (~600 kayıt): her seferde tamamını al, kaldırılanları işaretle
    return now - timedelta(days=BACKFILL_DAYS)


def check_gkd_health(con, fetched: int) -> str | None:
    """Bakanlık listesinden gelen kayıt sayısı şüpheli derecede düşükse uyarı metni döndürür."""
    active = con.execute("SELECT COUNT(*) FROM records WHERE source='TR_GKD' "
                         "AND COALESCE(removed_from_source,0)=0").fetchone()[0]
    if active >= 20 and fetched < active * MIN_GKD_RATIO:
        return (f"UYARI: Bakanlık listesinden {fetched} kayıt geldi, veritabanında {active} aktif kayıt var. "
                "Site yapısı değişmiş veya liste eksik gelmiş olabilir; kaldırma işlemi bu çalıştırmada yapılmadı.")
    return None


def prune_raw(raw_dir: Path, keep_days: int = RAW_KEEP_DAYS) -> int:
    if not raw_dir.exists():
        return 0
    limit = (datetime.now(TZ) - timedelta(days=keep_days)).date().isoformat()
    removed = 0
    for d in raw_dir.iterdir():
        if d.is_dir() and d.name < limit:
            shutil.rmtree(d, ignore_errors=True)
            removed += 1
    return removed


def collect(con, sources: list[str] | None = None, since: datetime | None = None,
            raw_dir: Path | None = None) -> dict[str, dict]:
    results = {}
    if raw_dir is not None:
        http.RAW_DIR.set(raw_dir)
        prune_raw(raw_dir)
    for name in sources or list(COLLECTORS):
        fetch = COLLECTORS[name]
        http.RAW_SOURCE.set(name)
        s = since if since is not None else _since_for(con, name)
        try:
            recs = fetch(since=s)
            for r in recs:
                r.category = categorize(r.issue, r.product)
            warning = check_gkd_health(con, len(recs)) if name == "TR_GKD" else None
            ins = storage.upsert(con, recs)
            if name == "TR_GKD" and s is None and recs and not warning:
                removed = storage.mark_removed_gkd(con, {r.uid for r in recs})
                if removed:
                    log.info("TR_GKD: %d kaydın kaynak durumu değişti", removed)
            if warning:
                log.warning(warning)
            storage.log_run(con, name, True, len(recs), ins, warning)
            con.commit()
            results[name] = {"ok": True, "fetched": len(recs), "inserted": ins}
            if warning:
                results[name]["warning"] = warning
            log.info("%s: %d kayıt alındı, %d yeni", name, len(recs), ins)
        except Exception as e:  # bir kaynağın hatası tüm hattı durdurmasın
            log.exception("%s toplanamadı", name)
            storage.log_run(con, name, False, 0, 0, f"{type(e).__name__}: {e}")
            con.commit()
            results[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return results


def reclassify(con) -> dict[str, int]:
    """Kurallar değiştiğinde mevcut kayıtların kategorilerini yeniden hesaplar ve
    artık filtreye takılan Resmi Gazete başlıklarını siler."""
    from .collectors.resmigazete import EXCLUDE, _lower
    changed = 0
    for uid, issue, product, cat in con.execute("SELECT uid, issue, product, category FROM records").fetchall():
        new = categorize(issue, product)
        if new != cat:
            con.execute("UPDATE records SET category=? WHERE uid=?", (new, uid))
            changed += 1
    removed = 0
    for uid, title in con.execute("SELECT uid, product FROM records WHERE source='RESMI_GAZETE'").fetchall():
        if any(x in _lower(title or "") for x in EXCLUDE):
            con.execute("DELETE FROM records WHERE uid=?", (uid,))
            removed += 1
    con.commit()
    return {"kategori_degisen": changed, "silinen_mevzuat": removed}
