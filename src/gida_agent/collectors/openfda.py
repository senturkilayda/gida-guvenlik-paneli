"""ABD FDA gıda geri çağırmaları (openFDA food/enforcement, resmi ve ücretsiz API).

Anahtarsız kullanımda günlük 1000 istek sınırı vardır; OPENFDA_API_KEY ortam
değişkeni verilirse kullanılır. openFDA verisi haftalık güncellenir.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .. import http
from ..geo import COUNTRY_NAME_TO_ISO2
from ..schema import KIND_RECALL, Record

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Istanbul")
API = "https://api.fda.gov/food/enforcement.json"
PAGE_SIZE = 100


def parse(payload: dict) -> list[Record]:
    if "results" not in payload:
        raise http.SourceError(f"openFDA yanıtında 'results' yok: {str(payload)[:200]}")
    out = []
    for x in payload["results"]:
        country = COUNTRY_NAME_TO_ISO2.get((x.get("country") or "").strip().lower(), "US")
        rid = x.get("recall_number") or None
        out.append(Record(
            source="OPENFDA", kind=KIND_RECALL,
            published=datetime.strptime(x["report_date"], "%Y%m%d").replace(tzinfo=TZ),
            country=country, company=x.get("recalling_firm"),
            product=(x.get("product_description") or "").strip()[:500],
            issue=(x.get("reason_for_recall") or "").strip(),
            risk=x.get("classification"), lot=(x.get("code_info") or None),
            external_id=rid or (f"event-{x['event_id']}-{x.get('product_description','')[:40]}" if x.get("event_id") else None),
            url=f"https://api.fda.gov/food/enforcement.json?search=recall_number:%22{rid}%22" if rid else API,
            extra={"status": x.get("status"), "state": x.get("state"),
                   "distribution": x.get("distribution_pattern"),
                   "voluntary_mandated": x.get("voluntary_mandated")},
        ))
    return out


def fetch(since: datetime | None = None, session=None) -> list[Record]:
    session = session or http.new_session()
    since = since or datetime.now(TZ) - timedelta(days=31)
    q = f"report_date:[{since:%Y%m%d}+TO+{datetime.now(TZ) + timedelta(days=1):%Y%m%d}]"
    key = os.getenv("OPENFDA_API_KEY")
    records, skip = [], 0
    while True:
        url = f"{API}?search={q}&sort=report_date:desc&limit={PAGE_SIZE}&skip={skip}"
        if key:
            url += f"&api_key={key}"
        r = http.get(session, url)
        if r.status_code == 404:   # openFDA: eşleşme yoksa 404 döner
            break
        if r.status_code != 200:
            raise http.SourceError(f"openFDA HTTP {r.status_code}: {r.text[:200]}")
        payload = r.json()
        batch = parse(payload)
        records.extend(batch)
        total = payload["meta"]["results"]["total"]
        skip += PAGE_SIZE
        log.info("openFDA: %d/%d", min(skip, total), total)
        if skip >= total or not batch or skip >= 25000:
            break
    return records
