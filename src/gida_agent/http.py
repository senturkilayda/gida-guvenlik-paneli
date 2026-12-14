"""Yeniden deneme (retry) destekli ortak HTTP oturumu."""
from __future__ import annotations

import contextvars
import gzip
import logging
from datetime import date
from pathlib import Path

import requests
from tenacity import (before_sleep_log, retry, retry_if_exception_type,
                      stop_after_attempt, wait_exponential)

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 gida-rapor-agent/1.0"
)
TIMEOUT = 45


# Ham yanıt arşivi: pipeline her kaynak için bu değişkenleri ayarlar.
RAW_DIR: contextvars.ContextVar[Path | None] = contextvars.ContextVar("RAW_DIR", default=None)
RAW_SOURCE: contextvars.ContextVar[str] = contextvars.ContextVar("RAW_SOURCE", default="bilinmeyen")
_counter: dict[str, int] = {}


def _archive(r: requests.Response) -> None:
    """Yanıtı data/raw/YYYY-MM-DD/<kaynak>_<n>.<uzantı>.gz olarak saklar."""
    base = RAW_DIR.get()
    if base is None or r.status_code != 200:
        return
    try:
        day = base / date.today().isoformat()
        day.mkdir(parents=True, exist_ok=True)
        src = RAW_SOURCE.get()
        _counter[src] = _counter.get(src, 0) + 1
        ext = "json" if "json" in r.headers.get("Content-Type", "") else "html"
        with gzip.open(day / f"{src}_{_counter[src]:04d}.{ext}.gz", "wb") as f:
            f.write(r.content)
    except Exception as e:  # arşiv hatası veri toplamayı durdurmasın
        log.warning("Ham yanıt arşivlenemedi: %s", e)


class SourceError(RuntimeError):
    """Kaynak beklenmeyen bir yanıt döndürdüğünde (şema değişti vb.)."""


def new_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"})
    return s


_retry = retry(
    reraise=True,
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, min=2, max=30),
    retry=retry_if_exception_type((requests.ConnectionError, requests.Timeout, requests.HTTPError)),
    before_sleep=before_sleep_log(log, logging.WARNING),
)


@_retry
def get(session: requests.Session, url: str, **kw) -> requests.Response:
    r = session.get(url, timeout=TIMEOUT, **kw)
    if r.status_code >= 500 or r.status_code == 429:
        r.raise_for_status()
    _archive(r)
    return r


@_retry
def post(session: requests.Session, url: str, **kw) -> requests.Response:
    r = session.post(url, timeout=TIMEOUT, **kw)
    if r.status_code >= 500 or r.status_code == 429:
        r.raise_for_status()
    _archive(r)
    return r
