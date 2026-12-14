"""Toplayıcı parser testleri. Fixture'lar 14.12.2026'da kaynaklardan alınan gerçek yanıtlardır
(rg_20261211.htm'deki 'Bal Tebliği' satırı filtre testi için eklenmiş örnektir)."""
import json
from datetime import date
from pathlib import Path

from gida_agent.classify import categorize
from gida_agent.collectors import openfda, rasff, resmigazete, tr_gkd
from gida_agent.schema import KIND_ADULTERATION, KIND_HEALTH_RISK

FX = Path(__file__).parent / "fixtures"


def load(name):
    return json.loads((FX / name).read_text("utf-8"))


def test_gkd_parse_fields():
    recs = tr_gkd.parse(load("gkd_L1.json"), KIND_ADULTERATION, "TaklitVeyaTagsisListe1")
    assert len(recs) == 8
    r = recs[0]
    assert r.province == "Manisa" and r.district == "TURGUTLU"
    assert r.brand is None                       # "-" boş sayılır
    assert r.issue == "Bitkisel Yağ Tespiti; Süt Yağı Harici Yağ Tespiti"   # </br> temizlendi
    assert r.published.tzinfo is not None and r.published.year == 2026
    assert {x.province for x in recs} >= {"İzmir", "İstanbul", "Ankara", "Adana"}


def test_gkd_uid_stable_and_unique():
    a = tr_gkd.parse(load("gkd_L1.json"), KIND_ADULTERATION, "x")
    b = tr_gkd.parse(load("gkd_L1.json"), KIND_ADULTERATION, "x")
    assert [r.uid for r in a] == [r.uid for r in b]
    assert len({r.uid for r in a}) == len(a)


def test_gkd_bad_payload_raises():
    import pytest
    with pytest.raises(Exception):
        tr_gkd.parse({"Durum": False, "Mesaj": "hata"}, KIND_HEALTH_RISK, "x")


def test_rasff_parse():
    recs = rasff.parse(load("rasff_page1.json"))
    assert len(recs) == 4
    figs = recs[0]
    assert figs.country == "TR" and figs.notifying_country == "BG" and figs.risk == "serious"
    assert recs[1].country == "??"               # menşei yok
    assert figs.external_id == "2026.11059"


def test_openfda_parse_handles_missing_recall_number():
    recs = openfda.parse(load("openfda.json"))
    assert len(recs) == 3
    assert recs[1].external_id and recs[1].external_id.startswith("event-")
    assert recs[0].risk == "Class I" and recs[0].country == "US"


def test_resmigazete_filter():
    html = (FX / "rg_20261211.htm").read_bytes().decode("cp1254")
    recs = resmigazete.parse(html, date(2026, 12, 11))
    titles = [r.product for r in recs]
    assert any("Türk Gıda Kodeksi Bal" in t for t in titles)
    assert not any("Araçların Satış" in t for t in titles)
    assert not any("Yargı" in t for t in titles)
    assert not any("Araştırma Merkezi" in t for t in titles)
    bal = [r for r in recs if "Bal" in r.product][0]
    assert bal.issue == "Tebliğler"
    assert bal.url.endswith("/2026/12/20261211-16.htm")


def test_categories():
    assert categorize("Kanatlı Eti Tespiti") == "Farklı tür et"
    assert categorize("Bitkisel Yağ Tespiti; Eritme Tuzu Tespiti") == "Yabancı yağ"
    assert categorize("İlaç Etken Maddesi Tespiti") == "İlaç etken maddesi"
    assert categorize("Ochratoxin A in fried figs from Türkiye") == "Mikotoksin"
    assert categorize("Salmonella in processed animal proteins (fishmeal)") == "Mikrobiyolojik / parazit"
    # 14.12.2026 canlı verisinde 'Diğer'e düşen gerçek örnekler
    assert categorize("Soya Tespiti") == "Ucuz ikame (bileşen)"
    assert categorize("Koyun Sütü Tespit Edilmemesi") == "Beyana aykırı içerik"
    assert categorize("Glycidol in banana chips from Ecuador") == "Kirletici (metal / proses)"
    assert categorize("Anisakis spp. in Argentinian hake") == "Mikrobiyolojik / parazit"
    assert categorize("Oxamyl on limes from Brazil") == "Pestisit kalıntısı"
    assert categorize("Novel food Tongkat Ali in food supplement") == "Yetkisiz bileşen / novel food"
    assert categorize("Consignment Soda drink from Thailand veterinary controls in Border Control Post") == "Belge / sınır kontrolü"
    assert categorize("Bone fragments in canned petfood") == "Yabancı madde"
    assert categorize("Imidacloprid in pomegranate from Egypt") == "Pestisit kalıntısı"   # İ/I sorunu
    assert categorize("Azoxystrobin in jackfruit") == "Pestisit kalıntısı"                # ek kalıbı
    assert categorize("Levamisole detected in hen eggs") == "Veteriner ilaç kalıntısı"
    assert categorize("Exceedance of PFOS in frozen redfish fillet") == "Kirletici (metal / proses)"
    assert categorize("The ingredients statement declares flour but not wheat.") == "Alerjen / etiket"
    assert categorize("Sensory non-compliance") == "Duyusal / bozulma"
    assert categorize("Unknown issue", "baby spinach") == "Diğer"   # pin -> spinach yanlış eşleşmesin
    assert categorize("% Yağ Oranının Düşük Olması") == "Bileşim / standart dışı"
