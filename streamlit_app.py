"""Gıda Güvenliği İzleme Paneli (Streamlit).

Yerelde:   streamlit run streamlit_app.py
Bulutta:   Streamlit Community Cloud bu dosyayı giriş noktası olarak kullanır.
Veri:      public/records.csv.gz ve public/meta.json (gida-agent export ile üretilir).

Tasarım: yalnızca Streamlit bileşenleri ve .streamlit/config.toml teması
(beyaz zemin, nötr griler, tek vurgu rengi koyu kırmızı). Özel CSS yoktur.
"""
from __future__ import annotations

import json
import sys
from datetime import timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from gida_agent import maps  # noqa: E402
from gida_agent.geo import country_name, tr_lower  # noqa: E402

PUBLIC = ROOT / "public"
KIND_TR = {"taklit_tagsis": "Taklit / tağşiş", "saglik_riski": "Sağlığı tehlikeye düşürecek",
           "uygunsuzluk": "Diğer uygunsuzluk", "geri_cagirma": "Geri çağırma / bildirim",
           "mevzuat": "Mevzuat"}
SOURCE_TR = {"TR_GKD": "Tarım ve Orman Bakanlığı", "RASFF": "AB RASFF", "OPENFDA": "ABD FDA",
             "RESMI_GAZETE": "Resmi Gazete"}
RED, INK, GREY, LIGHT, GRID = "#9B1C1C", "#1F2328", "#6B7280", "#C9CED4", "#EEF0F2"

st.set_page_config(page_title="Gıda güvenliği izleme", page_icon=":material/fact_check:", layout="wide")


# ---------- Yardımcılar ----------
@st.cache_data(ttl=3600)
def load() -> tuple[pd.DataFrame, dict]:
    df = pd.read_csv(PUBLIC / "records.csv.gz", dtype=str, keep_default_na=False)
    df["published"] = pd.to_datetime(df["published"], utc=True, format="ISO8601").dt.tz_convert("Europe/Istanbul")
    df["tarih"] = df["published"].dt.date
    df["tür"] = df["kind"].map(KIND_TR)
    df["kaynak"] = df["source"].map(SOURCE_TR)
    df["menşe"] = df["country"].map(country_name)
    df["category"] = df["category"].replace({"Diğer": "Sınıflandırılamayan"})
    meta = json.loads((PUBLIC / "meta.json").read_text("utf-8"))
    return df, meta


def tr_title(s: str) -> str:
    """Türkçe kurallarla 'ISIL İŞLEM GÖRMÜŞ' -> 'Isıl İşlem Görmüş'."""
    up = str.maketrans({"i": "İ", "ı": "I"})
    return " ".join(w[:1].translate(up).upper() + w[1:] for w in tr_lower(s).split())


def tr_sentence(s: str) -> str:
    s = tr_lower(s)
    return s[:1].translate(str.maketrans({"i": "İ", "ı": "I"})).upper() + s[1:]


def fmt_date(s) -> str:
    return pd.Timestamp(s).strftime("%d.%m.%Y") if s else "—"


def show_map(m, height: int):
    st.iframe(m.get_root().render(), height=height)


def bar_chart(series: pd.Series, n: int = 10, color: str = RED) -> alt.Chart | None:
    """Sıralı yatay çubuklar; değer ve pay çubuğun sonunda yazılı. Eksen çizgisi ve ızgara yok."""
    counts = series.value_counts()
    if counts.empty:
        return None
    total = int(counts.sum())
    d = counts.head(n).rename_axis("ad").reset_index(name="sayı")
    d["etiket"] = d["sayı"].map(lambda v: f"{v}  ·  %{round(100 * v / total)}")
    base = alt.Chart(d).encode(y=alt.Y("ad:N", sort="-x", title=None,
                                       axis=alt.Axis(labelLimit=240, labelFontSize=13, labelColor=INK,
                                                     domain=False, ticks=False, labelPadding=10)))
    bars = base.mark_bar(color=color, cornerRadiusEnd=3, height={"band": 0.62}).encode(
        x=alt.X("sayı:Q", axis=None, scale=alt.Scale(domainMax=float(d["sayı"].max()) * 1.22)),
        tooltip=[alt.Tooltip("ad:N", title="Tür"), alt.Tooltip("sayı:Q", title="Kayıt")])
    text = base.mark_text(align="left", dx=6, fontSize=12, color=GREY).encode(x="sayı:Q", text="etiket:N")
    return (bars + text).properties(height=max(140, 32 * len(d))).configure_view(stroke=None)


def weekly_chart(data: pd.DataFrame) -> alt.Chart | None:
    w = (data.assign(hafta=lambda d: d["published"].dt.tz_localize(None).dt.to_period("W").dt.start_time)
         .groupby(["hafta", "kaynak"]).size().reset_index(name="sayı"))
    if w.empty:
        return None
    order = ["Tarım ve Orman Bakanlığı", "AB RASFF", "ABD FDA"]
    w["sira"] = w["kaynak"].map({k: i for i, k in enumerate(order)})
    w["hafta_etiket"] = w["hafta"].dt.strftime("%d.%m")
    return alt.Chart(w).mark_bar(width={"band": 0.7}).encode(
        x=alt.X("hafta_etiket:O", title=None, sort=list(dict.fromkeys(w.sort_values("hafta")["hafta_etiket"])),
                axis=alt.Axis(labelAngle=0, labelColor=GREY, domainColor=LIGHT, ticks=False, labelOverlap=True)),
        y=alt.Y("sum(sayı):Q", title=None, axis=alt.Axis(labelColor=GREY, gridColor=GRID, domain=False,
                                                          ticks=False, tickCount=4)),
        color=alt.Color("kaynak:N", title=None, sort=order,
                        scale=alt.Scale(domain=order, range=[RED, "#4B5563", LIGHT]),
                        legend=alt.Legend(orient="top", direction="horizontal", labelColor=INK,
                                          symbolType="square", labelFontSize=12)),
        order=alt.Order("sira:Q"),
        tooltip=[alt.Tooltip("hafta_etiket:O", title="Hafta başı"),
                 alt.Tooltip("kaynak:N", title="Kaynak"), alt.Tooltip("sum(sayı):Q", title="Kayıt")],
    ).properties(height=240).configure_view(stroke=None)


# ---------- Veri ----------
if not (PUBLIC / "records.csv.gz").exists():
    st.error("Veri dosyası bulunamadı. Proje klasöründe `gida-agent export` komutunu çalıştırın.",
             icon=":material/error:")
    st.stop()

df, meta = load()
now = pd.Timestamp(meta["generated"])

# ---------- Kenar çubuğu ----------
with st.sidebar:
    st.subheader("Dönem")
    max_d = df["tarih"].max()
    preset = st.segmented_control("Dönem", ["7 gün", "30 gün", "90 gün", "Tümü"], default="90 gün",
                                  required=True, label_visibility="collapsed")
    days = {"7 gün": 7, "30 gün": 30, "90 gün": 90, "Tümü": 10_000}[preset]
    start, end = max_d - timedelta(days=days - 1), max_d
    st.caption(f"{start:%d.%m.%Y} – {end:%d.%m.%Y}")
    period = df[(df["tarih"] >= start) & (df["tarih"] <= end)]

    st.divider()
    st.subheader("Kaynak durumu")
    for src, label in SOURCE_TR.items():
        last_ok = meta.get("runs", {}).get(src)
        status = meta.get("last_status", {}).get(src, {})
        if not last_ok:
            st.markdown(f":red[:material/error:] **{label}**  \nhenüz güncellenmedi")
            continue
        age = (now.tz_localize(None) - pd.Timestamp(last_ok)).days
        when = f"{pd.Timestamp(last_ok):%d.%m.%Y %H:%M}"
        if not status.get("ok", True):
            st.markdown(f":red[:material/error:] **{label}**  \nson deneme başarısız")
        elif status.get("message") or age >= 2:
            st.markdown(f":orange[:material/warning:] **{label}**  \n{when}", help=status.get("message"))
        else:
            st.markdown(f":gray[:material/check_circle:] **{label}**  \n:gray[{when}]")

# ---------- Başlık ----------
st.title("Gıda güvenliği izleme")
st.caption(f"Türkiye'de taklit ve tağşiş tespitleri, AB ve ABD'de geri çağrılan ürünler, yeni gıda mevzuatı. "
           f"Son güncelleme {now:%d.%m.%Y %H:%M}.")

# ---------- Açılış: etikette yazan / içinden çıkan ----------
gkd = df[df.source == "TR_GKD"]
if not gkd.empty:
    last_day = gkd["tarih"].max()
    batch = gkd[gkd["tarih"] == last_day]
    examples = batch[batch.kind == "taklit_tagsis"].reset_index(drop=True)
    if examples.empty:
        examples = batch.reset_index(drop=True)
    i = st.session_state.get("ex", 0) % len(examples)
    r = examples.iloc[i]
    findings = [x.strip() for x in r["issue"].split(";") if x.strip()]
    found = findings[0].replace(" Tespiti", "").replace(" tespiti", "")

    with st.container(border=True):
        top = st.container(horizontal=True, vertical_alignment="center")
        top.markdown(f"**Bakanlığın son duyurusu · {last_day:%d.%m.%Y}**  \n"
                     f":gray[{len(batch)} ürün listeye eklendi. Örnek {i + 1} / {len(examples)}]")
        nav = top.container(horizontal=True, horizontal_alignment="right", width="content")
        if nav.button("Önceki", icon=":material/chevron_left:", type="tertiary"):
            st.session_state["ex"] = i - 1
            st.rerun()
        if nav.button("Sonraki", icon=":material/chevron_right:", icon_position="right", type="tertiary"):
            st.session_state["ex"] = i + 1
            st.rerun()

        left, right = st.columns(2, gap="large")
        with left:
            st.caption("Etikette yazan")
            st.subheader(tr_title(r["product"]), anchor=False)
        with right:
            st.caption("İçinden çıkan")
            st.subheader(f":red[{tr_sentence(found)}]", anchor=False)
            if len(findings) > 1:
                st.caption("Ayrıca: " + ", ".join(tr_sentence(x.replace(" Tespiti", "")) for x in findings[1:]))
        place = " / ".join(x for x in (r["province"], tr_title(r["district"]) if r["district"] else "") if x)
        st.caption(" · ".join(x for x in (r["company"], r["brand"], place,
                                           f"Parti {r['lot']}" if r["lot"] else "") if x))

# ---------- Göstergeler ----------
tr = period[period.source == "TR_GKD"]
ras = period[period.source == "RASFF"]
with st.container(horizontal=True):
    st.metric("Bakanlık listelerine eklenen ürün", len(tr), border=True)
    st.metric("AB RASFF bildirimi", len(ras), border=True)
    st.metric("Türkiye menşeli RASFF bildirimi", int((ras.country == "TR").sum()), border=True)
    st.metric("ABD FDA geri çağırması", int((period.source == "OPENFDA").sum()), border=True)

tab_ozet, tab_tr, tab_dunya, tab_mev, tab_rapor, tab_hak = st.tabs(
    ["Genel bakış", "Türkiye", "Dünya", "Mevzuat", "Raporlar", "Yöntem"])

# ---------- Genel bakış ----------
with tab_ozet:
    if tr.empty:
        st.info(f"Bakanlık seçilen dönemde duyuru yayımlamadı; son duyuru {fmt_date(meta.get('tr_son_duyuru'))}. "
                "Kenar çubuğundan daha uzun bir dönem seçebilirsiniz.", icon=":material/info:")
    rec = period[period.kind == "geri_cagirma"]
    left, right = st.columns(2, gap="medium")
    with left.container(border=True, height="stretch"):
        st.markdown("**Türkiye: tespit türleri**")
        st.caption(f"Bakanlık listeleri, {len(tr)} ürün. Değer ve toplam içindeki pay.")
        c = bar_chart(tr["category"])
        if c:
            st.altair_chart(c, use_container_width=True)
        else:
            st.caption("Bu dönemde kayıt yok.")
    with right.container(border=True, height="stretch"):
        st.markdown("**Dünya: geri çağırma nedenleri**")
        st.caption(f"AB RASFF ve ABD FDA, {len(rec)} kayıt. Değer ve toplam içindeki pay.")
        c = bar_chart(rec["category"], color="#4B5563")
        if c:
            st.altair_chart(c, use_container_width=True)
        else:
            st.caption("Bu dönemde kayıt yok.")
    with st.container(border=True):
        st.markdown("**Haftalık kayıt sayısı**")
        st.caption("Bakanlık listeleri toplu yayımlandığı için Türkiye verisi belirli haftalarda yoğunlaşır.")
        c = weekly_chart(period[period.kind != "mevzuat"])
        if c:
            st.altair_chart(c, use_container_width=True)
        else:
            st.caption("Bu dönemde kayıt yok.")

# ---------- Türkiye ----------
with tab_tr:
    tr_all = period[period.source == "TR_GKD"]
    f1, f2, f3, f4 = st.columns(4)
    kinds = f1.multiselect("Liste", sorted(tr_all["tür"].unique()), placeholder="Tümü")
    groups = f2.multiselect("Ürün grubu", sorted(tr_all["product_group"].unique()), placeholder="Tümü")
    cats = f3.multiselect("Tespit türü", sorted(tr_all["category"].unique()), placeholder="Tümü")
    provs = f4.multiselect("İl", sorted(tr_all["province"].unique()), placeholder="Tümü")
    q = st.text_input("Ara", placeholder="Ürün, firma, marka veya tespit: tereyağı, sucuk, bal…",
                      icon=":material/search:")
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
        hay = (d["product"] + " " + d["company"] + " " + d["brand"] + " " + d["issue"]).str.casefold()
        d = d[hay.str.contains(q.casefold(), regex=False)]
    if d.empty:
        st.info(f"Seçilen filtrelerle kayıt yok. Bakanlığın son duyurusu {fmt_date(meta.get('tr_son_duyuru'))}.",
                icon=":material/info:")
    else:
        with st.container(border=True):
            st.markdown(f"**İllere göre ürün sayısı** · {len(d)} ürün")
            st.caption("Bir ile tıklayınca o ildeki ürünler listelenir. Yakınlaştırmak için + ve − düğmelerini kullanın.")
            show_map(maps.turkey_map(d, "Ürün sayısı"), height=440)
        cols = {"tarih": "Tarih", "tür": "Liste", "province": "İl", "district": "İlçe", "company": "Firma",
                "brand": "Marka", "product": "Ürün", "issue": "Tespit", "category": "Tespit türü",
                "product_group": "Ürün grubu", "lot": "Parti/Seri", "url": "Kaynak"}
        st.dataframe(d[list(cols)].rename(columns=cols), hide_index=True, use_container_width=True,
                     column_config={"Kaynak": st.column_config.LinkColumn(display_text="Bakanlık"),
                                    "Tarih": st.column_config.DateColumn(format="DD.MM.YYYY")})
        st.download_button("CSV indir", d[list(cols)].rename(columns=cols).to_csv(index=False).encode("utf-8-sig"),
                           "turkiye_kayitlar.csv", "text/csv", icon=":material/download:")

# ---------- Dünya ----------
with tab_dunya:
    rec = period[period.kind == "geri_cagirma"]
    g1, g2, g3, g4 = st.columns([1, 1, 1, 0.8], vertical_alignment="bottom")
    srcs = g1.multiselect("Kaynak", sorted(rec["kaynak"].unique()), placeholder="Tümü")
    origins = g2.multiselect("Menşe ülke", sorted(rec["menşe"].unique()), placeholder="Tümü")
    wcats = g3.multiselect("Neden", sorted(rec["category"].unique()), placeholder="Tümü")
    only_tr = g4.toggle("Yalnızca Türkiye menşeli")
    w = rec
    if srcs:
        w = w[w["kaynak"].isin(srcs)]
    if origins:
        w = w[w["menşe"].isin(origins)]
    if wcats:
        w = w[w["category"].isin(wcats)]
    if only_tr:
        w = w[w["country"] == "TR"]
    if w.empty:
        st.info("Seçilen filtrelerle kayıt yok.", icon=":material/info:")
    else:
        with st.container(border=True):
            st.markdown(f"**Menşe ülkeye göre kayıt sayısı** · {len(w)} kayıt")
            st.caption("Menşei belirtilmemiş RASFF bildirimleri haritada yer almaz.")
            show_map(maps.world_map(w, "Kayıt sayısı"), height=460)
        cols = {"tarih": "Tarih", "kaynak": "Kaynak", "menşe": "Menşe", "product": "Konu / ürün",
                "issue": "Neden", "category": "Neden türü", "product_group": "Ürün kategorisi",
                "risk": "Risk / sınıf", "url": "Bağlantı"}
        st.dataframe(w[list(cols)].rename(columns=cols), hide_index=True, use_container_width=True,
                     column_config={"Bağlantı": st.column_config.LinkColumn(display_text="kaynak"),
                                    "Tarih": st.column_config.DateColumn(format="DD.MM.YYYY")})
        st.download_button("CSV indir", w[list(cols)].rename(columns=cols).to_csv(index=False).encode("utf-8-sig"),
                           "dunya_kayitlar.csv", "text/csv", icon=":material/download:")

# ---------- Mevzuat ----------
with tab_mev:
    mv = df[df.kind == "mevzuat"].sort_values("published", ascending=False)
    st.caption("Resmi Gazete'de yayımlanan, başlığında gıda ile ilgili anahtar kelime geçen düzenlemeler. "
               "Tüm dönem gösterilir.")
    if mv.empty:
        st.info("Henüz kayıt yok.", icon=":material/info:")
    for r in mv.itertuples():
        with st.container(border=True):
            st.markdown(f"[{r.product}]({r.url})  \n:gray[{r.tarih:%d.%m.%Y} · {r.issue}]")

# ---------- Raporlar ----------
with tab_rapor:
    st.caption("Her sabah üretilen raporlar. Dosyayı indirip tarayıcıda açın; haritalar ve tablolar dosyanın içindedir.")
    for label, folder in [("Aylık", "monthly"), ("Haftalık", "weekly"), ("Günlük", "daily")]:
        files = sorted((ROOT / "reports" / folder).glob("*.html"), reverse=True)[:12]
        with st.expander(f"{label} raporlar ({len(files)})", expanded=(folder == "monthly")):
            for f in files:
                st.download_button(f.stem, f.read_bytes(), f.name, "text/html", key=str(f),
                                   icon=":material/description:", type="tertiary")

# ---------- Yöntem ----------
with tab_hak:
    st.markdown("""
**Veriler nereden geliyor**

- [Tarım ve Orman Bakanlığı – Gıda Kamuoyu Duyurusu](https://guvenilirgida.tarimorman.gov.tr/gkd): taklit/tağşiş, sağlığı tehlikeye düşürecek ve diğer uygunsuzluk listeleri
- [RASFF Window](https://webgate.ec.europa.eu/rasff-window/screen/search): AB gıda ve yem bildirimleri (European Commission – RASFF, CC BY 4.0)
- [openFDA food enforcement](https://open.fda.gov/apis/food/enforcement/): ABD gıda geri çağırmaları
- [Resmi Gazete](https://www.resmigazete.gov.tr): günlük fihristte gıda ile ilgili başlıklar

**Bilmeniz gerekenler**

- Bu panel resmi bir kaynak değildir. Kesin bilgi için her kaydın kaynak bağlantısını kullanın.
- Bakanlık bir kaydı listeden kaldırdığında kayıt bu panelden de kaldırılır.
- Bakanlık ürün bazında ceza tutarı yayımlamaz; liste türü yaptırımın gerekçesini gösterir.
- RASFF'in herkese açık bölümünde marka ve firma adı yer almaz.
- Tespit türleri kural tabanlı atanır; "Sınıflandırılamayan" kuralların kapsamadığı kayıtlardır.
- openFDA verisi haftalık güncellenir ve doğrulanmamış kabul edilmelidir.
""")
