"""folium ile Türkiye il ve dünya ülke haritaları (choropleth)."""
from __future__ import annotations

import json

import folium
import pandas as pd
from branca.utilities import color_brewer

from .geo import TR_GEOJSON, WORLD_GEOJSON, iso2_to_iso3


MAP_BG = "#F6F7F9"
LINE = "#D5D9DE"
EMPTY = "#FFFFFF"


def _background(m: folium.Map):
    """Arka plan haritası yerine düz zemin: yalnızca il/ülke silüetleri görünür."""
    m.get_root().header.add_child(folium.Element(
        f"<style>.leaflet-container{{background:{MAP_BG}!important;font-family:Inter,Arial,sans-serif}}"
        ".leaflet-control-attribution{display:none}"
        ".legend text, .legend .caption{font-family:Inter,Arial,sans-serif;fill:#000}</style>"))


def _empty_note(m: folium.Map, text: str):
    folium.Marker(m.location, icon=folium.DivIcon(html=f'<div style="font:14px sans-serif;'
                  f'background:#fff;padding:4px 8px;border-radius:4px;width:220px">{text}</div>')).add_to(m)


def _bins(max_count: int) -> list[int]:
    """Kayıt sayıları için sınıf sınırları.

    Az kayıtta tam sayılar; çok kayıtta logaritmik adımlar (1, 3, 10, 30, …) kullanılır,
    böylece tek bir yoğun ülke/il geri kalanları soluklaştırmaz.
    ColorBrewer en az 3 renk ister, yani en az 4 sınır gerekir.
    """
    max_count = max(int(max_count), 1)
    if max_count <= 12:
        edges = sorted({0, 1, *[max(1, round(max_count * q)) for q in (0.33, 0.66)], max_count})
    else:
        steps = [1, 3, 10, 30, 100, 300, 1000, 3000]
        edges = [0] + [x for x in steps if x < max_count] + [max_count]
    while len(edges) < 4:
        edges.append(edges[-1] + 1)
    return edges


def _legend(m: folium.Map, choropleth, bins: list[int], palette: str, title: str):
    """Branca'nın doğrusal lejantı yerine aralık başına bir kutu: logaritmik aralıklarda okunaklı kalır."""
    for key in list(choropleth._children):
        if key.startswith("color_map"):
            del choropleth._children[key]
    colors = color_brewer(palette, n=len(bins) - 1)
    def label(i: int, lo: int, hi: int) -> str:
        first = max(lo + (1 if i else 0), 1)      # boyanan her bölgede en az 1 kayıt var
        return f"{first}–{hi}" if hi > first else f"{first}"

    cells = "".join(
        f'<div style="display:flex;align-items:center;gap:6px;margin:2px 0">'
        f'<span style="width:16px;height:12px;background:{c};border:1px solid #D5D9DE;border-radius:2px"></span>'
        f'<span>{label(i, lo, hi)}</span></div>'
        for i, (c, lo, hi) in enumerate(zip(colors, bins[:-1], bins[1:])))
    box = (f'<div style="position:absolute;top:10px;right:10px;z-index:9999;background:#fff;'
           f'border:1px solid #E3E6EA;border-radius:8px;padding:8px 10px;font:12px Inter,Arial,sans-serif;'
           f'color:#1F2328"><div style="font-weight:600;margin-bottom:4px">{title}</div>{cells}</div>')
    m.get_root().html.add_child(folium.Element(box))


def turkey_map(df: pd.DataFrame, title: str) -> folium.Map:
    """İl bazında kayıt sayısı + il popup'ında ürün/uygunsuzluk listesi."""
    m = folium.Map(location=[39.0, 35.4], zoom_start=6, tiles=None, zoom_control=True,
                   min_zoom=5, max_zoom=9, scroll_wheel_zoom=False)
    _background(m)
    geo = json.loads(TR_GEOJSON.read_text("utf-8"))
    counts = df.groupby("province").size() if not df.empty else pd.Series(dtype=int)
    details = {}
    for prov, g in (df.groupby("province") if not df.empty else []):
        items = "".join(f"<li>{(r.product or '')[:60]} — <i>{(r.issue or '')[:80]}</i></li>"
                        for r in g.head(8).itertuples())
        more = f"<li>… +{len(g) - 8}</li>" if len(g) > 8 else ""
        details[prov] = f"<b>{prov}</b>: {len(g)} kayıt<ul style='padding-left:16px'>{items}{more}</ul>"
    for f in geo["features"]:
        n = f["properties"]["name"]
        f["properties"]["sayi"] = int(counts.get(n, 0))
        f["properties"]["detay"] = details.get(n, f"<b>{n}</b>: kayıt yok")
    data = pd.DataFrame({"il": [f["properties"]["name"] for f in geo["features"]],
                         "sayi": [f["properties"]["sayi"] for f in geo["features"]]})
    if data["sayi"].sum() == 0:
        folium.GeoJson(geo, style_function=lambda _: {"fillColor": EMPTY, "color": LINE, "weight": 0.8,
                                                      "fillOpacity": 1}).add_to(m)
        _empty_note(m, f"{title}: bu dönemde kayıt yok")
        return m
    bins = _bins(int(data["sayi"].max()))
    ch = folium.Choropleth(geo_data=geo, data=data, columns=["il", "sayi"], key_on="feature.properties.name",
                      fill_color="Reds", bins=bins, fill_opacity=0.95, line_opacity=1,
                      line_color=LINE, line_weight=0.8, nan_fill_color=EMPTY,
                      legend_name=title).add_to(m)
    _legend(m, ch, bins, "Reds", title)
    folium.GeoJson(geo, style_function=lambda _: {"fillOpacity": 0, "weight": 0},
                   tooltip=folium.GeoJsonTooltip(["name", "sayi"], aliases=["İl", "Kayıt"]),
                   popup=folium.GeoJsonPopup(["detay"], labels=False, max_width=420)).add_to(m)
    return m


def world_map(df: pd.DataFrame, title: str) -> folium.Map:
    """Menşe ülkeye göre geri çağırma/bildirim sayısı."""
    m = folium.Map(location=[28, 15], zoom_start=2, tiles=None, min_zoom=1, max_zoom=6,
                   world_copy_jump=False, scroll_wheel_zoom=False)
    _background(m)
    geo = json.loads(WORLD_GEOJSON.read_text("utf-8"))
    conv = iso2_to_iso3()
    counts: dict[str, int] = {}
    subjects: dict[str, list[str]] = {}
    for r in df.itertuples():
        iso3 = conv.get(r.country)
        if not iso3:
            continue
        counts[iso3] = counts.get(iso3, 0) + 1
        subjects.setdefault(iso3, []).append(f"[{r.source}] {(r.issue or '')[:90]}")
    for f in geo["features"]:
        k = f["properties"]["iso3"]
        f["properties"]["sayi"] = counts.get(k, 0)
        lst = "".join(f"<li>{s}</li>" for s in subjects.get(k, [])[:8])
        f["properties"]["detay"] = f"<b>{f['properties']['name']}</b>: {counts.get(k, 0)}<ul>{lst}</ul>"
    data = pd.DataFrame({"iso3": list(counts), "sayi": list(counts.values())})
    if data.empty:
        folium.GeoJson(geo, style_function=lambda _: {"fillColor": EMPTY, "color": LINE, "weight": 0.5,
                                                      "fillOpacity": 1}).add_to(m)
        _empty_note(m, f"{title}: bu dönemde kayıt yok")
        return m
    bins = _bins(int(data["sayi"].max()))
    ch = folium.Choropleth(geo_data=geo, data=data, columns=["iso3", "sayi"], key_on="feature.properties.iso3",
                      fill_color="Reds", bins=bins, fill_opacity=0.95, line_opacity=1,
                      line_color=LINE, line_weight=0.5, nan_fill_color=EMPTY,
                      legend_name=title).add_to(m)
    _legend(m, ch, bins, "Reds", title)
    folium.GeoJson(geo, style_function=lambda _: {"fillOpacity": 0, "weight": 0},
                   tooltip=folium.GeoJsonTooltip(["name", "sayi"], aliases=["Ülke", "Kayıt"]),
                   popup=folium.GeoJsonPopup(["detay"], labels=False, max_width=420)).add_to(m)
    return m
