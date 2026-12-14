"""folium ile Türkiye il ve dünya ülke haritaları (choropleth)."""
from __future__ import annotations

import json

import folium
import pandas as pd

from .geo import TR_GEOJSON, WORLD_GEOJSON, iso2_to_iso3


def _empty_note(m: folium.Map, text: str):
    folium.Marker(m.location, icon=folium.DivIcon(html=f'<div style="font:14px sans-serif;'
                  f'background:#fff;padding:4px 8px;border-radius:4px;width:220px">{text}</div>')).add_to(m)


def _bins(max_count: int) -> list[int]:
    """Kayıt sayıları için tam sayı sınıf sınırları.

    ColorBrewer en az 3 renk ister, yani en az 4 sınır gerekir.
    """
    max_count = max(int(max_count), 1)
    base = {0, 1} if max_count < 20 else {0}     # büyük ölçekte 0 ve 1 etiketleri üst üste biner
    edges = sorted(base | {max(1, round(max_count * q)) for q in (0.25, 0.5, 0.75)} | {max_count})
    while len(edges) < 4:
        edges.append(edges[-1] + 1)
    return edges


def turkey_map(df: pd.DataFrame, title: str) -> folium.Map:
    """İl bazında kayıt sayısı + il popup'ında ürün/uygunsuzluk listesi."""
    m = folium.Map(location=[39.0, 35.2], zoom_start=6, tiles="OpenStreetMap")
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
        folium.GeoJson(geo, style_function=lambda _: {"fillColor": "#eee", "color": "#999", "weight": 0.6}).add_to(m)
        _empty_note(m, f"{title}: bu dönemde kayıt yok")
        return m
    folium.Choropleth(geo_data=geo, data=data, columns=["il", "sayi"], key_on="feature.properties.name",
                      fill_color="YlOrRd", bins=_bins(int(data["sayi"].max())), fill_opacity=0.8, line_opacity=0.4, nan_fill_color="#f0f0f0",
                      legend_name=f"{title} (kayıt sayısı)").add_to(m)
    folium.GeoJson(geo, style_function=lambda _: {"fillOpacity": 0, "weight": 0},
                   tooltip=folium.GeoJsonTooltip(["name", "sayi"], aliases=["İl", "Kayıt"]),
                   popup=folium.GeoJsonPopup(["detay"], labels=False, max_width=420)).add_to(m)
    return m


def world_map(df: pd.DataFrame, title: str) -> folium.Map:
    """Menşe ülkeye göre geri çağırma/bildirim sayısı."""
    m = folium.Map(location=[25, 15], zoom_start=2, tiles="OpenStreetMap")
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
        folium.GeoJson(geo, style_function=lambda _: {"fillColor": "#eee", "color": "#999", "weight": 0.4}).add_to(m)
        _empty_note(m, f"{title}: bu dönemde kayıt yok")
        return m
    folium.Choropleth(geo_data=geo, data=data, columns=["iso3", "sayi"], key_on="feature.properties.iso3",
                      fill_color="PuRd", bins=_bins(int(data["sayi"].max())), fill_opacity=0.8, line_opacity=0.3, nan_fill_color="#f5f5f5",
                      legend_name=f"{title} (menşe ülke)").add_to(m)
    folium.GeoJson(geo, style_function=lambda _: {"fillOpacity": 0, "weight": 0},
                   tooltip=folium.GeoJsonTooltip(["name", "sayi"], aliases=["Ülke", "Kayıt"]),
                   popup=folium.GeoJsonPopup(["detay"], labels=False, max_width=420)).add_to(m)
    return m
