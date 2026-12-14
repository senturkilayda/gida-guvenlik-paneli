"""Gıda Güvenliği İzleme Paneli (Streamlit).

Yerelde:   streamlit run streamlit_app.py
Bulutta:   Streamlit Community Cloud bu dosyayı giriş noktası olarak kullanır.
Veri:      public/records.csv.gz ve public/meta.json (gida-agent export ile üretilir).
"""
from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from gida_agent import maps  # noqa: E402
from gida_agent.geo import country_name  # noqa: E402

PUBLIC = ROOT / "public"
KIND_TR = {"taklit_tagsis": "Taklit / tağşiş", "saglik_riski": "Sağlığı tehlikeye düşürecek",
           "uygunsuzluk": "Diğer uygunsuzluk", "geri_cagirma": "Geri çağırma / bildirim",
           "mevzuat": "Mevzuat"}
SOURCE_TR = {"TR_GKD": "Tarım ve Orman Bakanlığı", "RASFF": "AB RASFF", "OPENFDA": "ABD FDA",
             "RESMI_GAZETE": "Resmi Gazete"}

st.set_page_config(page_title="Gıda Güvenliği İzleme Paneli", page_icon="🧪", layout="wide")


@st.cache_data(ttl=3600)
def load() -> tuple[pd.DataFrame, dict]:
    df = pd.read_csv(PUBLIC / "records.csv.gz", dtype=str, keep_default_na=False)
    df["published"] = pd.to_datetime(df["published"], utc=True, format="ISO8601").dt.tz_convert("Europe/Istanbul")
    df["tarih"] = df["published"].dt.date
    df["tür"] = df["kind"].map(KIND_TR)
    df["kaynak"] = df["source"].map(SOURCE_TR)
    df["menşe"] = df["country"].map(country_name)
    meta = json.loads((PUBLIC / "meta.json").read_text("utf-8"))
    return df, meta


def show_map(m, height=520):
    components.html(m.get_root().render(), height=height)


def fmt_date(s: str | None) -> str:
    return pd.Timestamp(s).strftime("%d.%m.%Y") if s else "—"


if not (PUBLIC / "records.csv.gz").exists():
    st.error("Veri dosyası bulunamadı. Önce `gida-agent export` komutunu çalıştırın.")
    st.stop()

df, meta = load()

# ---------- Kenar çubuğu: tarih aralığı ----------
st.sidebar.title("Filtreler")
max_d = df["tarih"].max()
preset = st.sidebar.radio("Dönem", ["Son 7 gün", "Son 30 gün", "Son 90 gün", "Tümü", "Özel"], index=1)
if preset == "Özel":
    start, end = st.sidebar.date_input("Tarih aralığı", (max_d - timedelta(days=30), max_d))
else:
    days = {"Son 7 gün": 7, "Son 30 gün": 30, "Son 90 gün": 90, "Tümü": 10_000}[preset]
    start, end = max_d - timedelta(days=days - 1), max_d
period = df[(df["tarih"] >= start) & (df["tarih"] <= end)]
st.sidebar.caption(f"Veri güncellemesi: {pd.Timestamp(meta['generated']).strftime('%d.%m.%Y %H:%M')}")
st.sidebar.caption(f"Bakanlık son duyuru: {fmt_date(meta.get('tr_son_duyuru'))}")

st.sidebar.subheader("Kaynak durumu")
now = pd.Timestamp(meta["generated"])
for src, label in SOURCE_TR.items():
    last_ok = meta.get("runs", {}).get(src)
    status = meta.get("last_status", {}).get(src, {})
    if not last_ok:
        st.sidebar.error(f"{label}: henüz başarılı güncelleme yok")
        continue
    age = (now.tz_localize(None) - pd.Timestamp(last_ok)).days
    text = f"{label}: {pd.Timestamp(last_ok):%d.%m.%Y %H:%M}"
    if not status.get("ok", True):
        st.sidebar.error(f"{text} · son deneme başarısız")
    elif status.get("message"):
        st.sidebar.warning(f"{text} · {status['message'][:120]}")
    elif age >= 2:
        st.sidebar.warning(f"{text} · {age} gündür güncellenmedi")
    else:
        st.sidebar.caption(f"✓ {text}")

st.title("Gıda Güvenliği İzleme Paneli")
st.caption(f"{start:%d.%m.%Y} – {end:%d.%m.%Y} · Türkiye taklit/tağşiş listeleri, AB RASFF ve ABD FDA geri çağırmaları, "
           "Resmi Gazete gıda mevzuatı")

tab_ozet, tab_tr, tab_dunya, tab_mev, tab_rapor, tab_hak = st.tabs(
    ["Özet", "Türkiye", "Dünya", "Mevzuat", "Raporlar", "Hakkında"])

# ---------- Özet ----------
with tab_ozet:
    tr = period[period.source == "TR_GKD"]
    ras = period[period.source == "RASFF"]
    c = st.columns(5)
    c[0].metric("Taklit / tağşiş", int((tr.kind == "taklit_tagsis").sum()))
    c[1].metric("Sağlığı tehlikeye düşürecek", int((tr.kind == "saglik_riski").sum()))
    c[2].metric("RASFF bildirimi", len(ras))
    c[3].metric("RASFF: Türkiye menşeli", int((ras.country == "TR").sum()))
    c[4].metric("FDA geri çağırma", int((period.source == "OPENFDA").sum()))
    if tr.empty:
        st.info(f"Bakanlık bu dönemde duyuru yayımlamadı. Son duyuru: {fmt_date(meta.get('tr_son_duyuru'))}. "
                "Bakanlık listeleri toplu ve düzensiz aralıklarla güncelliyor; daha uzun bir dönem seçebilirsiniz.")
    left, right = st.columns(2)
    with left:
        st.subheader("Türkiye: kategoriler")
        if not tr.empty:
            st.bar_chart(tr["category"].value_counts().head(12), horizontal=True)
    with right:
        st.subheader("Dünya: tehlike kategorileri")
        rec = period[period.kind == "geri_cagirma"]
        if not rec.empty:
            st.bar_chart(rec["category"].value_counts().head(12), horizontal=True)
    st.subheader("Haftalık kayıt sayısı")
    weekly = (period[period.kind != "mevzuat"]
              .assign(hafta=lambda d: d["published"].dt.tz_localize(None).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d"))
              .groupby(["hafta", "kaynak"]).size().unstack(fill_value=0))
    if not weekly.empty:
        st.bar_chart(weekly)

# ---------- Türkiye ----------
with tab_tr:
    tr_all = period[period.source == "TR_GKD"]
    f1, f2, f3, f4 = st.columns(4)
    kinds = f1.multiselect("Liste", sorted(tr_all["tür"].unique()), placeholder="Tümü")
    groups = f2.multiselect("Ürün grubu", sorted(tr_all["product_group"].unique()), placeholder="Tümü")
    cats = f3.multiselect("Kategori", sorted(tr_all["category"].unique()), placeholder="Tümü")
    provs = f4.multiselect("İl", sorted(tr_all["province"].unique()), placeholder="Tümü")
    q = st.text_input("Ürün, firma, marka veya tespit içinde ara", placeholder="örn. tereyağı, sucuk, bal")
    d = tr_all
    if kinds:
        d = d[d["tür"].isin(kinds)]
    if groups:
        d = d[d["product_group"].isin(groups)]
    if cats:
        d = d[d["category"].isin(cats)]
    if provs:
        d = d[d["province"].isin(provs)]
    if q:
        needle = q.casefold()
        hay = (d["product"] + " " + d["company"] + " " + d["brand"] + " " + d["issue"]).str.casefold()
        d = d[hay.str.contains(needle, regex=False)]
    st.caption(f"{len(d)} kayıt")
    if d.empty:
        st.info(f"Seçilen filtrelerle kayıt yok. Bakanlık son duyuru: {fmt_date(meta.get('tr_son_duyuru'))}.")
    else:
        show_map(maps.turkey_map(d, "TR uygunsuzlukları"))
        cols = {"tarih": "Tarih", "tür": "Liste", "province": "İl", "district": "İlçe", "company": "Firma",
                "brand": "Marka", "product": "Ürün", "issue": "Tespit", "category": "Kategori",
                "product_group": "Ürün grubu", "lot": "Parti/Seri", "url": "Kaynak"}
        st.dataframe(d[list(cols)].rename(columns=cols), hide_index=True, use_container_width=True,
                     column_config={"Kaynak": st.column_config.LinkColumn(display_text="Bakanlık")})
        st.download_button("CSV indir", d[list(cols)].rename(columns=cols).to_csv(index=False).encode("utf-8-sig"),
                           "turkiye_kayitlar.csv", "text/csv")

# ---------- Dünya ----------
with tab_dunya:
    rec = period[period.kind == "geri_cagirma"]
    g1, g2, g3, g4 = st.columns(4)
    srcs = g1.multiselect("Kaynak", sorted(rec["kaynak"].unique()), placeholder="Tümü")
    origins = g2.multiselect("Menşe ülke", sorted(rec["menşe"].unique()), placeholder="Tümü")
    wcats = g3.multiselect("Tehlike kategorisi", sorted(rec["category"].unique()), placeholder="Tümü")
    only_tr = g4.checkbox("Yalnızca Türkiye menşeli")
    w = rec
    if srcs:
        w = w[w["kaynak"].isin(srcs)]
    if origins:
        w = w[w["menşe"].isin(origins)]
    if wcats:
        w = w[w["category"].isin(wcats)]
    if only_tr:
        w = w[w["country"] == "TR"]
    st.caption(f"{len(w)} kayıt · Menşei bilinmeyen RASFF bildirimleri haritada yer almaz.")
    if not w.empty:
        show_map(maps.world_map(w, "Geri çağırmalar"))
        cols = {"tarih": "Tarih", "kaynak": "Kaynak", "menşe": "Menşe", "product": "Konu / ürün",
                "issue": "Neden", "category": "Kategori", "product_group": "Ürün kategorisi",
                "risk": "Risk / sınıf", "url": "Bağlantı"}
        st.dataframe(w[list(cols)].rename(columns=cols), hide_index=True, use_container_width=True,
                     column_config={"Bağlantı": st.column_config.LinkColumn(display_text="kaynak")})
        st.download_button("CSV indir", w[list(cols)].rename(columns=cols).to_csv(index=False).encode("utf-8-sig"),
                           "dunya_kayitlar.csv", "text/csv")

# ---------- Mevzuat ----------
with tab_mev:
    mv = df[df.kind == "mevzuat"].sort_values("published", ascending=False)
    st.caption("Resmi Gazete günlük fihristinde gıda ile ilgili anahtar kelimeleri içeren başlıklar (tüm dönem).")
    if mv.empty:
        st.info("Kayıt yok.")
    for r in mv.itertuples():
        st.markdown(f"- {r.tarih:%d.%m.%Y} · [{r.product}]({r.url}) · *{r.issue}*")

# ---------- Raporlar ----------
with tab_rapor:
    st.caption("Her gün otomatik üretilen raporlar. HTML dosyasını indirip tarayıcıda açın.")
    for label, folder in [("Aylık", "monthly"), ("Haftalık", "weekly"), ("Günlük", "daily")]:
        files = sorted((ROOT / "reports" / folder).glob("*.html"), reverse=True)[:12]
        with st.expander(f"{label} raporlar ({len(files)})", expanded=(folder == "monthly")):
            for f in files:
                st.download_button(f.stem, f.read_bytes(), f.name, "text/html", key=str(f))

# ---------- Hakkında ----------
with tab_hak:
    st.markdown("""
**Ne gösteriyor?** Türkiye'de Tarım ve Orman Bakanlığı'nın kamuoyuyla paylaştığı taklit/tağşiş,
sağlığı tehlikeye düşürecek ve diğer uygunsuzluk listeleri; AB'de RASFF bildirimleri; ABD'de FDA gıda
geri çağırmaları; Resmi Gazete'de yayımlanan gıda mevzuatı.

**Kaynaklar**
- [Tarım ve Orman Bakanlığı – Gıda Kamuoyu Duyurusu](https://guvenilirgida.tarimorman.gov.tr/gkd)
- [RASFF Window](https://webgate.ec.europa.eu/rasff-window/screen/search) (European Commission – RASFF, CC BY 4.0)
- [openFDA food enforcement](https://open.fda.gov/apis/food/enforcement/)
- [Resmi Gazete](https://www.resmigazete.gov.tr)

**Sınırlamalar**
- Bu panel resmi bir kaynak değildir. Kesin bilgi için her kaydın kaynak bağlantısını kullanın.
- Bakanlık bir kaydı listeden kaldırdığında kayıt bu panelden de kaldırılır.
- Bakanlık ürün bazında ceza tutarı yayımlamaz. Liste türü yaptırımın gerekçesini gösterir.
- RASFF'in herkese açık bölümünde marka ve firma adı yer almaz.
- Kategoriler kural tabanlıdır; "Diğer" kategorisi kuralların kapsamadığı kayıtlardır.
- openFDA verisi haftalık güncellenir ve doğrulanmamış kabul edilmelidir.

Kaynak kod: açık kaynak bileşenlerle (requests, pandas, folium, Streamlit) geliştirilmiştir.
""")
    st.json(meta.get("counts", {}), expanded=False)
