"""Ağ katmanı sahte yanıtlarla test edilir (gerçek siteye istek atılmaz)."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from gida_agent import pipeline, storage
from gida_agent.collectors import rasff, tr_gkd

FX = Path(__file__).parent / "fixtures"
TZ = ZoneInfo("Europe/Istanbul")

LIST_PAGE = """<html><form id="frmTagsisAra" action="/gkd">
<input type="hidden" name="KamuoyuDuyuruAra.ListeTurId" value="304">
<input type="hidden" name="SiteYayinDurumu" value="True">
<input type="hidden" name="_KamuoyuDuyuruAra_UrunGrupId" value="x"></form>
<script>var c=[{ 'data': "DuyuruTarihi", 'orderable': true },{ 'data': "FirmaAdi" }];</script></html>"""


class Resp:
    def __init__(self, payload=None, text="", status=200):
        self._p, self.text, self.status_code = payload, text, status

    def json(self):
        if self._p is None:
            raise ValueError("not json")
        return self._p


def test_gkd_fetch_payload_and_pagination(monkeypatch):
    rows = json.loads((FX / "gkd_L1.json").read_text("utf-8"))["data"]
    sent = []

    monkeypatch.setattr(tr_gkd.http, "get", lambda s, url, **k: Resp(text=LIST_PAGE))

    def fake_post(s, url, data=None, headers=None, **k):
        sent.append(data)
        start, length = int(data["start"]), int(data["length"])
        return Resp({"data": rows[start:start + length], "recordsTotal": len(rows), "recordsFiltered": len(rows)})

    monkeypatch.setattr(tr_gkd.http, "post", fake_post)
    monkeypatch.setattr(tr_gkd, "PAGE_SIZE", 3)
    recs = tr_gkd.fetch(session=object())
    # 3 liste x 8 kayıt, sayfa boyutu 3 -> her liste için 3 istek
    assert len(recs) == 24 and len(sent) == 9
    p = sent[0]
    assert p["KamuoyuDuyuruAra.ListeTurId"] == "304"            # formdan okundu
    assert "_KamuoyuDuyuruAra_UrunGrupId" not in p             # '_' ile başlayan alan gönderilmez
    assert p["columns[1][data]"] == "FirmaAdi" and p["columns[0][searchable]"] == "true"
    assert p["Order[0][column]"] == "DuyuruTarihi"


def test_gkd_fetch_stops_at_since(monkeypatch):
    rows = json.loads((FX / "gkd_L1.json").read_text("utf-8"))["data"]
    calls = []
    monkeypatch.setattr(tr_gkd.http, "get", lambda s, url, **k: Resp(text=LIST_PAGE))

    def fake_post(s, url, data=None, **k):
        calls.append(1)
        start, length = int(data["start"]), int(data["length"])
        return Resp({"data": rows[start:start + length], "recordsFiltered": 8000})

    monkeypatch.setattr(tr_gkd.http, "post", fake_post)
    monkeypatch.setattr(tr_gkd, "PAGE_SIZE", 2)
    since = tr_gkd.parse_date(rows[2]["DuyuruTarihi"])
    recs = tr_gkd.fetch(since=since, session=object())
    assert all(r.published >= since for r in recs)
    assert len(calls) <= 3 * 2                     # recordsFiltered=8000 olsa da erken durdu


def test_gkd_html_instead_of_json_raises(monkeypatch):
    monkeypatch.setattr(tr_gkd.http, "get", lambda s, url, **k: Resp(text=LIST_PAGE))
    monkeypatch.setattr(tr_gkd.http, "post", lambda *a, **k: Resp(text="<html>Hata oluştu!</html>"))
    import pytest
    with pytest.raises(tr_gkd.http.SourceError):
        tr_gkd.fetch(session=object())


def test_rasff_fetch_paginates_until_since(monkeypatch):
    page = json.loads((FX / "rasff_page1.json").read_text("utf-8"))
    bodies = []

    def fake_post(s, url, json=None, **k):
        bodies.append(json)
        return Resp(page)

    monkeypatch.setattr(rasff.http, "post", fake_post)
    recs = rasff.fetch(since=datetime(2026, 12, 1, tzinfo=TZ), session=object())
    assert bodies[0] == {"parameters": {"pageNumber": 1, "itemsPerPage": rasff.PAGE_SIZE}}
    assert len(bodies) == 1                          # sayfada 01.12'den eski kayıt var -> dur
    assert all(r.published >= datetime(2026, 12, 1, tzinfo=TZ) for r in recs)


def test_pipeline_isolates_failing_source(tmp_path, monkeypatch):
    from gida_agent import collectors

    def boom(since=None):
        raise RuntimeError("site kapalı")

    good = lambda since=None: rasff.parse(json.loads((FX / "rasff_page1.json").read_text("utf-8")))  # noqa: E731
    monkeypatch.setattr(pipeline, "COLLECTORS", {"TR_GKD": boom, "RASFF": good})
    with storage.connect(tmp_path / "db.sqlite") as con:
        res = pipeline.collect(con)
        assert res["TR_GKD"]["ok"] is False and "site kapalı" in res["TR_GKD"]["error"]
        assert res["RASFF"]["ok"] and res["RASFF"]["inserted"] == 4
        runs = storage.last_runs(con)
        assert set(runs.source) == {"TR_GKD", "RASFF"}
        cats = [r[0] for r in con.execute("SELECT category FROM records")]
        assert "Mikotoksin" in cats                   # sınıflandırma uygulandı
    _ = collectors


def test_gkd_removed_records_hidden(tmp_path, monkeypatch):
    from gida_agent import publish
    from gida_agent.schema import KIND_ADULTERATION
    data = json.loads((FX / "gkd_L1.json").read_text("utf-8"))
    full = tr_gkd.parse(data, KIND_ADULTERATION, "x")
    calls = {"n": 0}

    def gkd(since=None):
        calls["n"] += 1
        return full if calls["n"] == 1 else full[1:]     # ikinci günde ilk kayıt listeden kalktı

    monkeypatch.setattr(pipeline, "COLLECTORS", {"TR_GKD": gkd})
    with storage.connect(tmp_path / "db.sqlite") as con:
        pipeline.collect(con)
        pipeline.collect(con)
        assert con.execute("SELECT COUNT(*) FROM records WHERE removed_from_source=1").fetchone()[0] == 1
        publish.export(con, tmp_path / "public")
    import pandas as pd
    out = pd.read_csv(tmp_path / "public" / "records.csv.gz")
    assert len(out) == len(full) - 1
    assert json.loads((tmp_path / "public" / "meta.json").read_text("utf-8"))["counts"]["TR_GKD"] == len(full) - 1


def test_health_check_blocks_mass_removal(tmp_path, monkeypatch):
    from gida_agent.schema import KIND_ADULTERATION
    recs = tr_gkd.parse(json.loads((FX / "gkd_L1.json").read_text("utf-8")), KIND_ADULTERATION, "x")
    many = []
    for i in range(30):                                   # 240 aktif kayıt üret
        for r in recs:
            r2 = tr_gkd.parse(json.loads((FX / "gkd_L1.json").read_text("utf-8")), KIND_ADULTERATION, "x")[0]
            r2.lot, r2.product = f"{i}", f"{r.product}-{i}"
            many.append(r2)
    calls = {"n": 0}

    def gkd(since=None):
        calls["n"] += 1
        return many if calls["n"] == 1 else many[:10]     # 2. gün liste neredeyse boş geldi

    monkeypatch.setattr(pipeline, "COLLECTORS", {"TR_GKD": gkd})
    with storage.connect(tmp_path / "db.sqlite") as con:
        pipeline.collect(con)
        res = pipeline.collect(con)
        assert "warning" in res["TR_GKD"]
        assert con.execute("SELECT COUNT(*) FROM records WHERE removed_from_source=1").fetchone()[0] == 0


def test_raw_archive_and_backup(tmp_path, monkeypatch):
    import gzip
    from gida_agent import http as h

    class R:
        status_code, content, headers = 200, b'{"a":1}', {"Content-Type": "application/json"}

    monkeypatch.setattr(pipeline, "COLLECTORS", {"RASFF": lambda since=None: (h._archive(R()), [])[1]})
    raw = tmp_path / "raw"
    old = raw / "2000-01-01"
    old.mkdir(parents=True)
    with storage.connect(tmp_path / "db.sqlite") as con:
        pipeline.collect(con, raw_dir=raw)
        files = list(raw.rglob("RASFF_*.json.gz"))
        assert len(files) == 1 and gzip.open(files[0]).read() == b'{"a":1}'
        assert not old.exists()                            # 90 günden eski arşiv silindi
        for _ in range(3):
            b = storage.backup(con, tmp_path / "bk", keep=2)
        assert b.exists() and len(list((tmp_path / "bk").glob("*.sqlite"))) == 1
