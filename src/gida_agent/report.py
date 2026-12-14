"""Günlük / haftalık / aylık rapor üretimi (HTML + Markdown + CSV)."""
from __future__ import annotations

import logging
import html as _html
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import llm, maps, storage
from .geo import country_name
from .schema import (KIND_ADULTERATION, KIND_HEALTH_RISK, KIND_NONCOMPLIANCE,
                     KIND_RECALL, KIND_REGULATION)

log = logging.getLogger(__name__)
TZ = ZoneInfo("Europe/Istanbul")
TEMPLATES = Path(__file__).parent / "templates"
PERIOD_TR = {"daily": "Günlük", "weekly": "Haftalık", "monthly": "Aylık"}
KIND_TR = {KIND_ADULTERATION: "Taklit / tağşiş", KIND_HEALTH_RISK: "Sağlığı tehlikeye düşürecek",
           KIND_NONCOMPLIANCE: "Diğer uygunsuzluk", KIND_RECALL: "Geri çağırma / bildirim",
           KIND_REGULATION: "Mevzuat"}
TABLE_LIMIT = 300


@dataclass
class Window:
    period: str
    start: datetime
    end: datetime

    @property
    def label(self) -> str:
        last = (self.end - timedelta(seconds=1)).date()
        if self.period == "daily":
            return f"{self.start:%d.%m.%Y}"
        return f"{self.start:%d.%m.%Y} – {last:%d.%m.%Y}"

    @property
    def slug(self) -> str:
        if self.period == "daily":
            return f"gunluk_{self.start:%Y-%m-%d}"
        if self.period == "weekly":
            y, w, _ = self.start.isocalendar()
            return f"haftalik_{y}-H{w:02d}"
        return f"aylik_{self.start:%Y-%m}"

    def previous(self) -> "Window":
        if self.period == "monthly":
            prev_start = (self.start - timedelta(days=1)).replace(day=1)
            return Window(self.period, prev_start, self.start)
        span = self.end - self.start
        return Window(self.period, self.start - span, self.start)


def window(period: str, ref: date | None = None) -> Window:
    """Varsayılan: tamamlanmış son dönem (dün, geçen hafta, geçen ay)."""
    today = datetime.now(TZ).date()

    def dt(d: date) -> datetime:
        return datetime(d.year, d.month, d.day, tzinfo=TZ)

    if period == "daily":
        d = ref or today - timedelta(days=1)
        return Window(period, dt(d), dt(d + timedelta(days=1)))
    if period == "weekly":
        d = ref or today - timedelta(days=7)
        monday = d - timedelta(days=d.weekday())
        return Window(period, dt(monday), dt(monday + timedelta(days=7)))
    if period == "monthly":
        d = ref or (today.replace(day=1) - timedelta(days=1))
        first = d.replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return Window(period, dt(first), dt(nxt))
    raise ValueError(f"Bilinmeyen dönem: {period}")


def _top(s: pd.Series, n: int = 10) -> list[tuple[str, int]]:
    s = s.dropna()
    s = s[s.astype(str).str.len() > 0]
    return [(str(k), int(v)) for k, v in s.value_counts().head(n).items()]


def build_stats(df: pd.DataFrame, prev: pd.DataFrame, w: Window) -> dict:
    tr = df[df.source == "TR_GKD"] if not df.empty else df
    rasff = df[df.source == "RASFF"] if not df.empty else df
    fda = df[df.source == "OPENFDA"] if not df.empty else df
    count = lambda d, k: int((d.kind == k).sum()) if not d.empty else 0  # noqa: E731
    return {
        "donem": PERIOD_TR[w.period], "tarih_araligi": w.label,
        "toplam_kayit": int(len(df)), "onceki_donem_toplam": int(len(prev)),
        "tur_bazinda": {KIND_TR[k]: count(df, k) for k in KIND_TR},
        "onceki_tur_bazinda": {KIND_TR[k]: count(prev, k) for k in KIND_TR},
        "tr_en_cok_il": _top(tr.province) if not tr.empty else [],
        "tr_kategoriler": _top(tr.category) if not tr.empty else [],
        "tr_urun_gruplari": _top(tr.product_group) if not tr.empty else [],
        "tr_tekrarlayan_firmalar": [x for x in (_top(tr.company, 10) if not tr.empty else []) if x[1] > 1],
        "rasff_turkiye_menseli": int((rasff.country == "TR").sum()) if not rasff.empty else 0,
        "rasff_en_cok_mense": _top(rasff.country.map(country_name)) if not rasff.empty else [],
        "rasff_kategoriler": _top(rasff.category) if not rasff.empty else [],
        "fda_class_I": int((fda.risk == "Class I").sum()) if not fda.empty else 0,
        "fda_kategoriler": _top(fda.category) if not fda.empty else [],
        "mevzuat_basliklari": df[df.kind == KIND_REGULATION]["product"].tolist() if not df.empty else [],
    }


def _embed(m) -> str:
    """Haritayı bağımsız bir iframe olarak gömer (rapor tek dosya kalır)."""
    doc = m.get_root().render()
    return (f'<iframe srcdoc="{_html.escape(doc, quote=True)}" '
            'style="width:100%;height:520px;border:0" loading="lazy"></iframe>')


def _rows(df: pd.DataFrame, cols: list[str]) -> list[dict]:
    d = df.head(TABLE_LIMIT).copy()
    d["tarih"] = d["published"].dt.strftime("%d.%m.%Y")
    for c in ("country", "notifying_country"):
        if c in d:
            d[c] = d[c].map(country_name)
    return d[["tarih"] + cols].fillna("").to_dict("records")


def render(con, w: Window, out_dir: Path, use_llm: bool = True) -> dict[str, Path]:
    df = storage.load(con, w.start, w.end)
    prev = storage.load(con, *(lambda p: (p.start, p.end))(w.previous()))
    stats = build_stats(df, prev, w)
    last = con.execute("SELECT MAX(published) FROM records WHERE source='TR_GKD' AND published < ?",
                       (w.end.isoformat(),)).fetchone()[0]
    stats["tr_son_duyuru"] = (datetime.fromisoformat(last).astimezone(TZ).strftime("%d.%m.%Y")
                              if last else None)
    summary = llm.summarize(stats, PERIOD_TR[w.period]) if use_llm else None

    def part(kind=None, source=None):
        if df.empty:
            return df
        m = pd.Series(True, index=df.index)
        if kind:
            m &= df.kind == kind
        if source:
            m &= df.source == source
        return df[m]

    adult, health, nonc = part(KIND_ADULTERATION), part(KIND_HEALTH_RISK), part(KIND_NONCOMPLIANCE)
    rasff, fda, regs = part(KIND_RECALL, "RASFF"), part(KIND_RECALL, "OPENFDA"), part(KIND_REGULATION)
    tr_all = pd.concat([adult, health, nonc]) if not df.empty else df
    recalls = pd.concat([rasff, fda]) if not df.empty else df

    tr_cols = ["province", "district", "company", "brand", "product", "issue", "category", "product_group"]
    ctx = {
        "w": w, "period_tr": PERIOD_TR[w.period], "stats": stats, "summary": summary,
        "generated": datetime.now(TZ).strftime("%d.%m.%Y %H:%M"),
        "kind_tr": KIND_TR, "limit": TABLE_LIMIT,
        "adult": _rows(adult, tr_cols) if not adult.empty else [], "n_adult": len(adult),
        "health": _rows(health, tr_cols) if not health.empty else [], "n_health": len(health),
        "nonc": _rows(nonc, tr_cols) if not nonc.empty else [], "n_nonc": len(nonc),
        "rasff": _rows(rasff, ["country", "notifying_country", "product", "product_group", "risk", "category", "url"]) if not rasff.empty else [],
        "n_rasff": len(rasff),
        "rasff_tr": _rows(rasff[rasff.country == "TR"], ["notifying_country", "product", "risk", "url"]) if not rasff.empty else [],
        "fda": _rows(fda, ["company", "product", "issue", "risk", "category"]) if not fda.empty else [], "n_fda": len(fda),
        "regs": _rows(regs, ["product", "issue", "url"]) if not regs.empty else [],
        "map_tr": _embed(maps.turkey_map(tr_all if not tr_all.empty else pd.DataFrame(columns=["province"]),
                                  "Ürün sayısı (il)")),
        "map_world": _embed(maps.world_map(recalls if not recalls.empty else pd.DataFrame(columns=["country", "source", "issue"]),
                                    "Kayıt sayısı (menşe ülke)")),
    }
    env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html"]))
    out_dir = out_dir / w.period
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "html": out_dir / f"{w.slug}.html",
        "md": out_dir / f"{w.slug}.md",
        "csv": out_dir / f"{w.slug}.csv",
    }
    paths["html"].write_text(env.get_template("report.html.j2").render(**ctx), "utf-8")
    md_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=False)
    paths["md"].write_text(md_env.get_template("report.md.j2").render(**ctx), "utf-8")
    export = df.copy()
    if not export.empty:
        export["published"] = export["published"].dt.strftime("%Y-%m-%d %H:%M")
    export.to_csv(paths["csv"], index=False, encoding="utf-8-sig")
    log.info("%s raporu: %s (%d kayıt)", PERIOD_TR[w.period], paths["html"], len(df))
    return paths
