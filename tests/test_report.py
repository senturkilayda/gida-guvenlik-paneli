import json
from datetime import date
from pathlib import Path

from gida_agent import report, storage
from gida_agent.classify import categorize
from gida_agent.collectors import openfda, rasff, resmigazete, tr_gkd
from gida_agent.schema import KIND_ADULTERATION, KIND_HEALTH_RISK, KIND_NONCOMPLIANCE

FX = Path(__file__).parent / "fixtures"


def all_records():
    j = lambda n: json.loads((FX / n).read_text("utf-8"))  # noqa: E731
    recs = (tr_gkd.parse(j("gkd_L1.json"), KIND_ADULTERATION, "TaklitVeyaTagsisListe1")
            + tr_gkd.parse(j("gkd_L2.json"), KIND_NONCOMPLIANCE, "TaklitVeyaTagsisListe2")
            + tr_gkd.parse(j("gkd_ST.json"), KIND_HEALTH_RISK, "SagligiTehlikeyeDusurecek")
            + rasff.parse(j("rasff_page1.json")) + openfda.parse(j("openfda.json"))
            + resmigazete.parse((FX / "rg_20261211.htm").read_bytes().decode("cp1254"), date(2026, 12, 11)))
    for r in recs:
        r.category = categorize(r.issue, r.product)
    return recs


def test_upsert_is_idempotent(tmp_path):
    recs = all_records()
    with storage.connect(tmp_path / "db.sqlite") as con:
        assert storage.upsert(con, recs) == len(recs)
        assert storage.upsert(con, recs) == 0


def test_windows():
    w = report.window("weekly", date(2026, 12, 9))
    assert w.start.date() == date(2026, 12, 7) and w.end.date() == date(2026, 12, 14)
    m = report.window("monthly", date(2026, 12, 9))
    assert m.start.date() == date(2026, 12, 1) and m.end.date() == date(2027, 1, 1)
    assert m.previous().start.date() == date(2026, 11, 1)
    assert report.window("daily", date(2026, 12, 11)).slug == "gunluk_2026-12-11"


def test_render_all_periods(tmp_path):
    recs = all_records()
    with storage.connect(tmp_path / "db.sqlite") as con:
        storage.upsert(con, recs)
        out = {}
        for period, d in [("daily", date(2026, 12, 11)), ("weekly", date(2026, 12, 11)), ("monthly", date(2026, 12, 11))]:
            out[period] = report.render(con, report.window(period, d), tmp_path / "reports", use_llm=False)
    html = out["monthly"]["html"].read_text("utf-8")
    assert "Taklit veya tağşiş yapılan gıdalar" in html
    assert "leaflet" in html.lower()                      # haritalar gömülü
    assert "Ochratoxin A in fried figs" in html           # TR menşeli RASFF
    assert "Türk Gıda Kodeksi Bal" in html
    md = out["monthly"]["md"].read_text("utf-8")
    assert "| Toplam kayıt |" in md
    daily_md = out["daily"]["md"].read_text("utf-8")
    assert "Türk Gıda Kodeksi Bal" in daily_md            # 11.12 tarihli mevzuat
    import pandas as pd
    csv = pd.read_csv(out["monthly"]["csv"])
    assert len(csv) > 0 and "category" in csv.columns


def test_empty_period_renders(tmp_path):
    with storage.connect(tmp_path / "db.sqlite") as con:
        p = report.render(con, report.window("daily", date(2020, 1, 1)), tmp_path / "r", use_llm=False)
    assert "Bu dönemde kayıt yok" in p["html"].read_text("utf-8")


def test_llm_guard_rejects_invented_numbers(monkeypatch):
    from gida_agent import llm
    stats = {"toplam_kayit": 12, "il": [["Ankara", 3]]}
    assert llm._numbers("Toplam 12 kayıt, Ankara 3") <= llm._numbers(json.dumps(stats))
    assert not llm._numbers("Toplam 15 kayıt") <= llm._numbers(json.dumps(stats))


def test_reclassify_updates_and_prunes(tmp_path):
    from gida_agent import pipeline
    recs = all_records()
    with storage.connect(tmp_path / "db.sqlite") as con:
        storage.upsert(con, recs)
        con.execute("UPDATE records SET category='Diğer'")
        con.execute("INSERT INTO records (uid,source,kind,published,product,first_seen) VALUES "
                    "('x','RESMI_GAZETE','mevzuat','2026-12-11T00:00:00+03:00',"
                    "'X Üniversitesi Gıda Uygulama ve Araştırma Merkezi Yönetmeliği','now')")
        res = pipeline.reclassify(con)
        assert res["kategori_degisen"] > 0 and res["silinen_mevzuat"] == 1
        assert con.execute("SELECT COUNT(*) FROM records WHERE category='Diğer' AND source='TR_GKD'").fetchone()[0] == 0
