"""Komut satırı arayüzü.

    gida-agent collect                 # tüm kaynakları topla
    gida-agent report daily|weekly|monthly [--date YYYY-MM-DD]
    gida-agent run                     # günlük iş: topla + dünkü rapor (+pazartesi haftalık, ayın 1'i aylık)
    gida-agent schedule --at 08:30     # sürekli açık kalıp her gün çalıştırır
    gida-agent reclassify              # kurallar değişince kategorileri güncelle
    gida-agent status                  # son çalıştırmalar
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import pipeline, report, storage
from .collectors import COLLECTORS

TZ = ZoneInfo("Europe/Istanbul")
ROOT = Path(os.getenv("GIDA_AGENT_HOME", Path.cwd()))
DB = ROOT / "data" / "gida.sqlite"
RAW = ROOT / "data" / "raw"
BACKUP = ROOT / "data" / "backup"
REPORTS = ROOT / "reports"
log = logging.getLogger("gida_agent")


def _setup_logging(verbose: bool):
    (ROOT / "data").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(), logging.FileHandler(ROOT / "data" / "agent.log", encoding="utf-8")])


def cmd_collect(args) -> int:
    since = datetime.fromisoformat(args.since).replace(tzinfo=TZ) if args.since else None
    with storage.connect(DB) as con:
        res = pipeline.collect(con, args.source or None, since, raw_dir=RAW)
    for k, v in res.items():
        print(f"{k:13s} {'OK ' if v['ok'] else 'HATA'} {v}")
    return 0 if any(v["ok"] for v in res.values()) else 1


def cmd_report(args) -> int:
    ref = date.fromisoformat(args.date) if args.date else None
    with storage.connect(DB) as con:
        paths = report.render(con, report.window(args.period, ref), REPORTS, use_llm=not args.no_llm)
    for k, p in paths.items():
        print(f"{k}: {p}")
    return 0


def daily_job(no_llm: bool = False) -> int:
    today = datetime.now(TZ).date()
    with storage.connect(DB) as con:
        if today.weekday() == 0 or not any(BACKUP.glob("gida_*.sqlite")):
            log.info("Veritabanı yedeği: %s", storage.backup(con, BACKUP))
        res = pipeline.collect(con, raw_dir=RAW)
        report.render(con, report.window("daily"), REPORTS, use_llm=not no_llm)
        if today.weekday() == 0:
            report.render(con, report.window("weekly"), REPORTS, use_llm=not no_llm)
        if today.day == 1:
            report.render(con, report.window("monthly"), REPORTS, use_llm=not no_llm)
        from . import publish
        publish.export(con, ROOT / "public")
    for k, v in res.items():
        if v.get("warning"):
            log.warning("%s: %s", k, v["warning"])
    failed = [k for k, v in res.items() if not v["ok"]]
    if failed:
        log.warning("Hata veren kaynaklar: %s (rapor diğer kaynaklarla üretildi)", ", ".join(failed))
    return 0


def cmd_schedule(args) -> int:
    import schedule  # github.com/dbader/schedule
    schedule.every().day.at(args.at).do(daily_job, no_llm=args.no_llm)
    log.info("Zamanlayıcı başladı: her gün %s. Durdurmak için Ctrl+C.", args.at)
    if args.now:
        daily_job(args.no_llm)
    while True:
        schedule.run_pending()
        time.sleep(30)


def cmd_export(args) -> int:
    from . import publish
    with storage.connect(DB) as con:
        meta = publish.export(con, ROOT / "public")
    print(meta)
    return 0


def cmd_reclassify(args) -> int:
    with storage.connect(DB) as con:
        print(pipeline.reclassify(con))
    return 0


def cmd_status(args) -> int:
    with storage.connect(DB) as con:
        print(storage.last_runs(con, 20).to_string(index=False))
        print()
        print(con.execute("SELECT source, COUNT(*), MAX(published) FROM records GROUP BY source").fetchall())
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="gida-agent", description="Gıda güvenliği rapor ajanı")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("collect", help="kaynakları topla")
    c.add_argument("--source", action="append", choices=list(COLLECTORS))
    c.add_argument("--since", help="YYYY-MM-DD (varsayılan: otomatik)")
    c.set_defaults(func=cmd_collect)

    r = sub.add_parser("report", help="rapor üret")
    r.add_argument("period", choices=["daily", "weekly", "monthly"])
    r.add_argument("--date", help="dönem içindeki herhangi bir gün (YYYY-MM-DD)")
    r.add_argument("--no-llm", action="store_true")
    r.set_defaults(func=cmd_report)

    j = sub.add_parser("run", help="günlük iş (cron / Görev Zamanlayıcı için)")
    j.add_argument("--no-llm", action="store_true")
    j.set_defaults(func=lambda a: daily_job(a.no_llm))

    s = sub.add_parser("schedule", help="sürekli çalışan zamanlayıcı")
    s.add_argument("--at", default="08:30")
    s.add_argument("--now", action="store_true", help="başlarken bir kez hemen çalıştır")
    s.add_argument("--no-llm", action="store_true")
    s.set_defaults(func=cmd_schedule)

    ex = sub.add_parser("export", help="web paneli için public/ verisini üret")
    ex.set_defaults(func=cmd_export)

    rc = sub.add_parser("reclassify", help="kurallar değişince kategorileri yeniden hesapla")
    rc.set_defaults(func=cmd_reclassify)

    st = sub.add_parser("status", help="son çalıştırmalar")
    st.set_defaults(func=cmd_status)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
