"""İsteğe bağlı LLM özeti (Anthropic API).

LLM yalnızca kodun hesapladığı özet istatistikleri görür ve yorum yazar.
Uydurma rakama karşı koruma: özetteki her sayı, verilen istatistiklerde
geçmiyorsa özet reddedilir ve rapora eklenmez.
ANTHROPIC_API_KEY tanımlı değilse bu adım atlanır.
"""
from __future__ import annotations

import json
import logging
import os
import re

log = logging.getLogger(__name__)
DEFAULT_MODEL = "claude-sonnet-5-5"

PROMPT = """Aşağıda bir gıda güvenliği izleme sisteminin {period} dönemine ait istatistikleri var.
Bu verilere dayanarak Türkçe, sade ve profesyonel 1-2 paragraflık bir yönetici özeti yaz.
Kurallar:
- Yalnızca verilen JSON'daki bilgileri kullan. Yeni sayı, firma, neden veya yorum uydurma.
- Sayı kullanırsan JSON'daki değeri aynen kullan; yüzde veya oran hesaplama.
- Neden-sonuç iddiası kurma; yalnızca gözlemleri aktar.
- Abartılı ifade, övgü ve kalıp girişler kullanma.

İSTATİSTİKLER:
{stats}
"""


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", text))


def summarize(stats: dict, period: str) -> str | None:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        import anthropic
    except ImportError:
        log.warning("anthropic paketi yüklü değil; LLM özeti atlandı")
        return None
    stats_json = json.dumps(stats, ensure_ascii=False, default=str)
    try:
        client = anthropic.Anthropic(api_key=key)
        msg = client.messages.create(
            model=os.getenv("GIDA_LLM_MODEL", DEFAULT_MODEL), max_tokens=700,
            messages=[{"role": "user", "content": PROMPT.format(period=period, stats=stats_json)}])
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    except Exception as e:  # rapor LLM olmadan da üretilmeli
        log.warning("LLM özeti alınamadı: %s", e)
        return None
    unknown = _numbers(text) - _numbers(stats_json)
    if unknown:
        log.warning("LLM özeti veride olmayan sayılar içeriyor (%s); özet kullanılmadı", sorted(unknown))
        return None
    return text
