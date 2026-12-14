"""Resmi Gazete: gıda ile ilgili mevzuatı günlük fihristten süzer.

Günlük fihrist: https://www.resmigazete.gov.tr/eskiler/YYYY/MM/YYYYMMDD.htm (windows-1254)
Başlıklarda gıda ile ilgili anahtar kelimeler aranır. Bu bir kelime filtresidir;
kaçırılan veya gereksiz yakalanan başlıklar olabilir, KEYWORDS ile ayarlanır.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .. import http
from ..schema import KIND_REGULATION, Record

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Istanbul")
BASE = "https://www.resmigazete.gov.tr/eskiler/{d:%Y}/{d:%m}/"

KEYWORDS = [
    "gıda", "gida", "türk gıda kodeksi", "yem", "veteriner", "hayvan sağlığı", "zirai",
    "tarım ve orman", "pestisit", "bitki koruma", "kalıntı", "su ürünleri", "süt",
    "et ve et ürünleri", "bal", "takviye edici", "katkı maddesi", "etiketleme",
    "hijyen", "resmi kontrol", "ithalat denetim", "5996", "tağşiş", "taklit",
]
_kw_re = re.compile(r"(?<![a-zçğıöşü])(" + "|".join(re.escape(k) for k in KEYWORDS) + r")(?![a-zçğıöşü])", re.I)
# Başlıkta geçse de gıda mevzuatı olmayan kalıplar (örn. üniversite merkez yönetmelikleri)
EXCLUDE = ["uygulama ve araştırma merkezi", "atama", "yüksekokul", "fakültesi"]
_SECTION_RE = re.compile(r"^(YÖNETMELİKLER|TEBLİĞLER|KANUNLAR|CUMHURBAŞKANI KARARLARI|"
                         r"KURUL KARARLARI|GENELGELER|YARGI BÖLÜMÜ|ATAMA KARARLARI)$")


def _lower(s: str) -> str:
    return s.replace("İ", "i").replace("I", "ı").lower()


def parse(html: str, day: date) -> list[Record]:
    soup = BeautifulSoup(html, "html.parser")
    out, section = [], None
    for el in soup.find_all(["a", "div", "p", "span"]):
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if el.name != "a":
            if el.find(["a", "div", "p"]) is None and _SECTION_RE.match(text):
                section = text[0] + _lower(text[1:])
            continue
        href = el.get("href") or ""
        if not text.startswith(("–", "-")) or "ilanlar" in href:
            continue
        title = text.lstrip("–- ").strip()
        low = _lower(title)
        if not _kw_re.search(low) or any(x in low for x in EXCLUDE):
            continue
        out.append(Record(
            source="RESMI_GAZETE", kind=KIND_REGULATION,
            published=datetime(day.year, day.month, day.day, tzinfo=TZ), country="TR",
            product=title, issue=section or "Mevzuat", external_id=f"{day:%Y%m%d}-{href}",
            url=(BASE.format(d=day) + href) if not href.startswith("http") else href,
            extra={"section": section},
        ))
    return out


def fetch(since: datetime | None = None, session=None) -> list[Record]:
    session = session or http.new_session()
    today = datetime.now(TZ).date()
    start = (since.date() if since else today - timedelta(days=7))
    records, failed, days = [], [], 0
    d = start
    while d <= today:
        days += 1
        url = BASE.format(d=d) + f"{d:%Y%m%d}.htm"
        try:
            r = http.get(session, url)
        except Exception as e:      # tek bir günün hatası diğer günleri durdurmasın
            log.warning("Resmi Gazete %s alınamadı: %s", d, e)
            failed.append(d)
            d += timedelta(days=1)
            continue
        if r.status_code == 200:
            r.encoding = "windows-1254"
            got = parse(r.text, d)
            records.extend(got)
            log.info("Resmi Gazete %s: %d gıda başlığı", d, len(got))
        elif r.status_code != 404:
            log.warning("Resmi Gazete %s: HTTP %d", d, r.status_code)
        d += timedelta(days=1)
    if failed and len(failed) == days:
        raise http.SourceError(f"Resmi Gazete: hiçbir gün alınamadı ({failed[0]}…{failed[-1]})")
    return records
