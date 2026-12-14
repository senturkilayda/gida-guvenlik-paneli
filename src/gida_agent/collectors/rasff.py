"""AB RASFF Window toplayıcısı (herkese açık bölüm).

Uç nokta RASFF Window'un kendi arayüzünün kullandığı herkese açık API'dir:
    POST https://webgate.ec.europa.eu/rasff-window/backend/public/notification/search/consolidated/
    gövde: {"parameters": {"pageNumber": 1, "itemsPerPage": 100}}
Sonuçlar en yeniden eskiye sıralı gelir. Belgelenmiş resmi bir API değildir;
yapı değişirse SourceError fırlatılır. Marka/firma bilgisi herkese açık değildir.
Veri: European Commission - RASFF, CC BY 4.0.
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

from .. import http
from ..schema import KIND_RECALL, Record

log = logging.getLogger(__name__)
TZ_BRUSSELS = ZoneInfo("Europe/Brussels")
TZ = ZoneInfo("Europe/Istanbul")
API = "https://webgate.ec.europa.eu/rasff-window/backend/public/notification/search/consolidated/"
DETAIL = "https://webgate.ec.europa.eu/rasff-window/screen/notification/{id}"
PAGE_SIZE = 100
MAX_PAGES = 50


def parse(payload: dict) -> list[Record]:
    if "notifications" not in payload:
        raise http.SourceError(f"RASFF yanıtında 'notifications' yok: {str(payload)[:200]}")
    out = []
    for n in payload["notifications"]:
        when = datetime.strptime(n["ecValidationDate"], "%d-%m-%Y %H:%M:%S").replace(tzinfo=TZ_BRUSSELS).astimezone(TZ)
        origins = [c.get("isoCode") for c in (n.get("originCountries") or []) if c.get("isoCode")]
        origins = [c for c in origins if c != "UO"]  # unknown origin
        notifier = (n.get("notifyingCountry") or {}).get("isoCode")
        subject = (n.get("subject") or "").strip()
        out.append(Record(
            source="RASFF", kind=KIND_RECALL, published=when,
            country=origins[0] if origins else "??",
            product=subject, issue=subject,
            product_group=(n.get("productCategory") or {}).get("description"),
            risk=(n.get("riskDecision") or {}).get("description"),
            notifying_country=notifier, external_id=str(n.get("reference") or n.get("notifId")),
            url=DETAIL.format(id=n.get("notifId")),
            extra={"classification": (n.get("notificationClassification") or {}).get("description"),
                   "product_type": (n.get("productType") or {}).get("description"),
                   "origin_countries": origins},
        ))
    return out


def fetch(since: datetime | None = None, session=None) -> list[Record]:
    session = session or http.new_session()
    records: list[Record] = []
    for page in range(1, MAX_PAGES + 1):
        r = http.post(session, API, json={"parameters": {"pageNumber": page, "itemsPerPage": PAGE_SIZE}},
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
        if r.status_code != 200:
            raise http.SourceError(f"RASFF HTTP {r.status_code}: {r.text[:200]}")
        batch = parse(r.json())
        records.extend(batch)
        log.info("RASFF sayfa %d: %d kayıt", page, len(batch))
        if not batch or since is None or min(b.published for b in batch) < since:
            break
    if since:
        records = [r for r in records if r.published >= since]
    return records
