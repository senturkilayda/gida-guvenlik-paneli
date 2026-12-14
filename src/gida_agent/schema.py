"""Bütün kaynakların dönüştürüldüğü ortak kayıt şeması."""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime

# Kayıt türleri
KIND_ADULTERATION = "taklit_tagsis"     # TR: taklit veya tağşiş
KIND_NONCOMPLIANCE = "uygunsuzluk"      # TR: diğer mevzuata aykırılıklar (liste 2)
KIND_HEALTH_RISK = "saglik_riski"       # TR: sağlığı tehlikeye düşürecek gıdalar
KIND_RECALL = "geri_cagirma"            # FDA / RASFF bildirimleri
KIND_REGULATION = "mevzuat"             # Resmi Gazete


@dataclass
class Record:
    source: str                 # "TR_GKD", "RASFF", "OPENFDA", "RESMI_GAZETE"
    kind: str                   # yukarıdaki KIND_* değerlerinden biri
    published: datetime         # kaynağın yayın/duyuru zamanı (Europe/Istanbul, tz-aware)
    country: str                # ISO-3166 alpha-2 (örn. "TR"); ürünün menşei/olayın ülkesi
    product: str
    issue: str                  # tespit edilen uygunsuzluk / geri çağırma nedeni
    url: str
    province: str | None = None         # yalnızca TR (il)
    district: str | None = None         # yalnızca TR (ilçe)
    company: str | None = None
    brand: str | None = None
    product_group: str | None = None    # kaynağın kendi ürün grubu
    risk: str | None = None             # FDA class / RASFF risk kararı
    notifying_country: str | None = None
    lot: str | None = None
    external_id: str | None = None      # kaynağın kendi kimliği (varsa)
    category: str | None = None         # classify.py tarafından doldurulur
    extra: dict = field(default_factory=dict)

    @property
    def uid(self) -> str:
        """Mükerrer kaydı ayıklamak için kararlı anahtar.

        Kaynak kimliği varsa onu, yoksa içerik alanlarının özetini kullanır.
        """
        if self.external_id:
            key = f"{self.source}|{self.external_id}"
        else:
            key = "|".join(
                str(x or "").strip().upper()
                for x in (self.source, self.kind, self.published.date(), self.company,
                          self.brand, self.product, self.issue, self.lot, self.province)
            )
        return hashlib.sha1(key.encode("utf-8")).hexdigest()

    def to_row(self) -> dict:
        d = asdict(self)
        d["uid"] = self.uid
        d["published"] = self.published.isoformat()
        return d
