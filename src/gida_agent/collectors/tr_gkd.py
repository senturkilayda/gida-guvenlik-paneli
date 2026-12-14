"""Tarım ve Orman Bakanlığı - Gıda Kamuoyu Duyurusu (GKD) toplayıcısı.

Site listeleri DataTables ile çiziyor; veri şu uç noktadan JSON olarak geliyor:
    POST https://guvenilirgida.tarimorman.gov.tr/GuvenilirGida/GKD/DataTablesList

Liste türü, liste sayfasındaki arama formunun gizli alanlarıyla seçiliyor
(örn. ListeTurId=304 -> taklit/tağşiş). Form alanlarını sayfadan okuyoruz;
böylece Bakanlık bir kimliği değiştirirse kod kendiliğinden uyum sağlar.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .. import http
from ..geo import normalize_province, tr_lower
from ..schema import (KIND_ADULTERATION, KIND_HEALTH_RISK, KIND_NONCOMPLIANCE,
                      Record)

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Istanbul")
BASE = "https://guvenilirgida.tarimorman.gov.tr"
API = f"{BASE}/GuvenilirGida/GKD/DataTablesList"

LISTS = {
    # sayfa yolu: (kayıt türü, yedek form alanları)
    "TaklitVeyaTagsisListe1": (KIND_ADULTERATION, {
        "KamuoyuDuyuruAra.HaricTut": "", "KamuoyuDuyuruAra.ListeTurId": "304",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakIdler": "",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakId": "0", "SiteYayinDurumu": "True",
        "KamuoyuDuyuruAra.DuyuruTarihi": "", "KamuoyuDuyuruAra.UrunGrupId": ""}),
    "TaklitVeyaTagsisListe2": (KIND_NONCOMPLIANCE, {
        "KamuoyuDuyuruAra.HaricTut": "304", "KamuoyuDuyuruAra.ListeTurId": "",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakIdler": "",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakId": "0", "SiteYayinDurumu": "True",
        "KamuoyuDuyuruAra.DuyuruTarihi": "", "KamuoyuDuyuruAra.UrunGrupId": ""}),
    "SagligiTehlikeyeDusurecek": (KIND_HEALTH_RISK, {
        "KamuoyuDuyuruAra.ListeTurId": "",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakIdler": "",
        "KamuoyuDuyuruAra.IdariYaptirimYasalDayanakId": "", "SiteYayinDurumu": "True",
        "KamuoyuDuyuruAra.DuyuruTarihi": "", "KamuoyuDuyuruAra.UrunGrupId": ""}),
}
COLUMNS = ["DuyuruTarihi", "FirmaAdi", "Marka", "UrunAdi", "Uygunsuzluk",
           "PartiSeriNo", "FirmaIlce", "FirmaIl", "UrunGrupAdi"]
PAGE_SIZE = 100
_DATE_RE = re.compile(r"/Date\((-?\d+)\)/")


def _clean(v) -> str | None:
    if v is None:
        return None
    v = re.sub(r"\s+", " ", str(v)).strip()
    return None if v in ("", "-") else v


def _issue(raw: str | None) -> str:
    parts = re.split(r"(?:<\s*/?\s*br\s*/?\s*>)+", raw or "", flags=re.I)
    parts = [p.strip(" ,;") for p in parts]
    return "; ".join(p for p in parts if p)


def parse_date(raw: str) -> datetime:
    m = _DATE_RE.search(raw or "")
    if not m:
        raise http.SourceError(f"GKD tarih biçimi beklenmedik: {raw!r}")
    return datetime.fromtimestamp(int(m.group(1)) / 1000, tz=timezone.utc).astimezone(TZ)


def parse(payload: dict, kind: str, page: str) -> list[Record]:
    if "data" not in payload:
        raise http.SourceError(f"GKD yanıtında 'data' yok: {str(payload)[:200]}")
    out = []
    for row in payload["data"]:
        il_raw = _clean(row.get("FirmaIl"))
        out.append(Record(
            source="TR_GKD", kind=kind, published=parse_date(row.get("DuyuruTarihi", "")),
            country="TR", province=normalize_province(il_raw) or (il_raw[0] + tr_lower(il_raw[1:]) if il_raw else None),
            district=_clean(row.get("FirmaIlce")),
            company=_clean(row.get("FirmaAdi")), brand=_clean(row.get("Marka")),
            product=_clean(row.get("UrunAdi")) or "?", issue=_issue(row.get("Uygunsuzluk")),
            product_group=_clean(row.get("UrunGrupAdi")), lot=_clean(row.get("PartiSeriNo")),
            url=f"{BASE}/GuvenilirGida/gkd/{page}?siteYayinDurumu=True",
            extra={"list": page},
        ))
    return out


def _form_fields(session, page: str) -> tuple[dict, list[str]]:
    """Liste sayfasındaki gizli form alanlarını ve sütun adlarını okur."""
    _, fallback = LISTS[page]
    try:
        html = http.get(session, f"{BASE}/GuvenilirGida/gkd/{page}?siteYayinDurumu=True").text
        soup = BeautifulSoup(html, "html.parser")
        form = soup.select_one("#frmTagsisAra, #frmTehlikeAra")
        fields = {}
        if form:
            for inp in form.find_all(["input", "select"]):
                name = inp.get("name")
                if name and not name.startswith("_"):
                    fields[name] = inp.get("value", "") or ""
        cols = re.findall(r"'data':\s*\"(\w+)\"", html)
        if fields and cols:
            return fields, cols
        log.warning("GKD %s: form okunamadı, yedek alanlar kullanılıyor", page)
    except Exception as e:  # sayfa okunamasa da API denenir
        log.warning("GKD %s sayfası okunamadı (%s); yedek alanlar kullanılıyor", page, e)
    return dict(fallback), COLUMNS


def _payload(fields: dict, cols: list[str], start: int, length: int) -> dict:
    p = dict(fields)
    p.update({"draw": "1", "start": str(start), "length": str(length), "search[value]": "",
              "order[0][column]": "0", "order[0][dir]": "desc",
              "Order[0][column]": cols[0], "Order[0][dir]": "desc"})
    for i, c in enumerate(cols):
        p.update({f"columns[{i}][data]": c, f"columns[{i}][name]": c,
                  f"columns[{i}][orderable]": "true", f"columns[{i}][searchable]": "true",
                  f"columns[{i}][search][value]": ""})
    return p


def fetch(since: datetime | None = None, session=None) -> list[Record]:
    """Üç listeyi çeker. `since` verilirse ondan eski kayıtlara ulaşınca durur."""
    session = session or http.new_session()
    records: list[Record] = []
    for page, (kind, _) in LISTS.items():
        fields, cols = _form_fields(session, page)
        start, total = 0, None
        while total is None or start < total:
            r = http.post(session, API, data=_payload(fields, cols, start, PAGE_SIZE),
                          headers={"X-Requested-With": "XMLHttpRequest",
                                   "Referer": f"{BASE}/GuvenilirGida/gkd/{page}?siteYayinDurumu=True"})
            try:
                payload = r.json()
            except ValueError as e:
                raise http.SourceError(f"GKD {page}: JSON yerine HTML döndü (istek biçimi değişmiş olabilir)") from e
            batch = parse(payload, kind, page)
            total = int(payload.get("recordsFiltered") or payload.get("recordsTotal") or 0)
            records.extend(batch)
            log.info("GKD %s: %d/%d", page, min(start + PAGE_SIZE, total), total)
            if not batch or (since and batch[-1].published < since):
                break
            start += PAGE_SIZE
    if since:
        records = [r for r in records if r.published >= since]
    return records
