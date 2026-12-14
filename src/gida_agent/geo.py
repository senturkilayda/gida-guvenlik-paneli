"""İl adı normalizasyonu ve ülke kodları."""
from __future__ import annotations

import json
import unicodedata
from functools import lru_cache
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"
TR_GEOJSON = ASSETS / "tr_provinces.geojson"
WORLD_GEOJSON = ASSETS / "world_countries.geojson"

# Kaynaklarda görülen yazımlar -> GeoJSON'daki ad
_ALIASES = {
    "afyonkarahisar": "Afyon",
    "afyon": "Afyon",
    "k.maraş": "Kahramanmaraş",
    "kmaras": "Kahramanmaraş",
    "içel": "Mersin",
}


def tr_lower(s: str) -> str:
    """Türkçe kurallarıyla küçük harfe çevirir (İ->i, I->ı)."""
    return s.replace("İ", "i").replace("I", "ı").lower().strip()


def _ascii_key(s: str) -> str:
    s = tr_lower(s).replace("ı", "i")
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c) and c.isalnum())


@lru_cache(maxsize=1)
def _province_index() -> dict[str, str]:
    names = [f["properties"]["name"] for f in json.loads(TR_GEOJSON.read_text("utf-8"))["features"]]
    idx = {_ascii_key(n): n for n in names}
    for alias, target in _ALIASES.items():
        idx[_ascii_key(alias)] = target
    return idx


def normalize_province(raw: str | None) -> str | None:
    """'MANİSA' -> 'Manisa', 'AFYONKARAHİSAR' -> 'Afyon'. Eşleşmezse None."""
    if not raw:
        return None
    return _province_index().get(_ascii_key(raw))


@lru_cache(maxsize=1)
def iso2_to_iso3() -> dict[str, str]:
    feats = json.loads(WORLD_GEOJSON.read_text("utf-8"))["features"]
    return {f["properties"]["iso2"]: f["properties"]["iso3"] for f in feats if f["properties"].get("iso2")}


@lru_cache(maxsize=1)
def iso2_to_name() -> dict[str, str]:
    feats = json.loads(WORLD_GEOJSON.read_text("utf-8"))["features"]
    names = {f["properties"]["iso2"]: f["properties"]["name"] for f in feats if f["properties"].get("iso2")}
    names.update({"TR": "Türkiye", "??": "Bilinmiyor"})
    return names


def country_name(iso2: str | None) -> str:
    if not iso2:
        return "Bilinmiyor"
    return iso2_to_name().get(iso2, iso2)


# FDA "country" alanı ülke adı verir; sık görülenler
COUNTRY_NAME_TO_ISO2 = {
    "united states": "US", "canada": "CA", "mexico": "MX", "china": "CN", "india": "IN",
    "turkey": "TR", "türkiye": "TR", "turkiye": "TR", "italy": "IT", "spain": "ES",
    "germany": "DE", "france": "FR", "japan": "JP", "korea, republic of": "KR",
    "south korea": "KR", "vietnam": "VN", "thailand": "TH", "brazil": "BR",
    "peru": "PE", "chile": "CL", "united kingdom": "GB", "netherlands": "NL",
}
