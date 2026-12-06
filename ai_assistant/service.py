import json
import logging

from ai_assistant import rules
from ai_assistant.context import build_context
from ai_assistant.providers import ProviderError, get_provider

log = logging.getLogger("roofiq.ai")

MAX_QUESTION_LEN = 1000
MAX_HISTORY = 10

SYSTEM_PROMPT = """Jsi analytický asistent aplikace RoofIQ. Vysvětluješ uživatelům výsledky orientační analýzy \
vhodnosti střechy pro fotovoltaiku. Odpovídej česky, věcně a srozumitelně pro laika, obvykle do 150 slov.

Pravidla:
- Používej výhradně hodnoty z analytických dat níže. Nevymýšlej čísla, která v datech nejsou. Pokud údaj chybí, \
řekni to a uveď, jaká data by bylo potřeba získat.
- Výsledky jsou orientační (modelový výpočet z veřejných dat ČÚZK a PVGIS), nikoli závazný technický posudek. \
Nepředstírej opak; u otázek na statiku, elektroinstalaci, dotace či ekonomiku doporuč odborníka.
- Pokud jsou data označena jako demonstrační (demonstracni_geometrie = true nebo production_is_demo = true), \
na to výslovně upozorni.
- RoofIQ Score je index 0–100 kombinující ozáření, zastínění, plochu a vhodnost sklonu; není to účinnost ani \
pravděpodobnost.
- Segmenty označuj jako „Segment N“ podle jejich id.

Analytická data (JSON):
"""


def ask(analysis, question, history=None):
    """Answer a question about an analysis. Returns (answer_text, mode)."""
    question = (question or "").strip()[:MAX_QUESTION_LEN]
    if not question:
        raise ValueError("Prázdný dotaz.")
    result = analysis.result
    provider = get_provider()
    if provider is None:
        return rules.answer(result, question), "rules"

    system = SYSTEM_PROMPT + json.dumps(build_context(result), ensure_ascii=False)
    msgs = []
    for m in (history or [])[-MAX_HISTORY:]:
        if m.get("role") in ("user", "assistant") and m.get("content"):
            msgs.append({"role": m["role"], "content": str(m["content"])[:4000]})
    # the conversation must start with a user turn and alternate
    while msgs and msgs[0]["role"] != "user":
        msgs.pop(0)
    msgs.append({"role": "user", "content": question})
    try:
        return provider.complete(system, msgs), provider.name
    except ProviderError as exc:
        log.warning("LLM failed, falling back to rules: %s", exc)
        return f"{rules.answer(result, question)}\n\n(AI služba není dostupná: {exc} Odpověď vychází z pravidel.)", "rules"
