"""
The two things the app asks the RAG layer for:

  ask()           free-form question, optionally about one ticker
  signal_brief()  the core project question for a Signal card: how do pivot levels,
                  the next-day prediction and filing risk clauses line up?
"""
import json
import time

from ..models import RagQuery
from . import config, llm, retrieval, strategies

SYSTEM_PROMPT = """You are Hermes, a research assistant inside a trading simulator.
Rules:
- Use ONLY the numbered filing excerpts and the strategy outputs you are given.
- Cite excerpts inline as [1], [2] right after the claim they support.
- If the excerpts do not answer the question, say so plainly instead of guessing.
- Strategy outputs are simple rule-based models; describe them as signals, not certainties.
- Be concise: short paragraphs or bullets, under 250 words.
- End with one line: "Educational simulation, not financial advice."
"""


def _format_excerpts(chunks):
    lines = []
    for i, c in enumerate(chunks, start=1):
        where = ', '.join(x for x in [c['symbol'], c['doc_type'], c['filed_date'], c['section']] if x)
        lines.append(f'[{i}] ({where})\n{c["content"]}')
    return '\n\n'.join(lines) or '(no excerpts found)'


def _compact_strategies(s):
    if not s:
        return '(none)'
    keep = {k: s[k] for k in ('as_of', 'pivot', 'next_day', 'volume', 'screener', 'index_event', 'notes') if k in s}
    return json.dumps(keep, default=str, indent=1)


def _fallback_answer(chunks, reason):
    if not chunks:
        return (f'{reason}\n\nNo matching filing text was found either. Ingest filings for this '
                f'ticker (python manage.py ingest_filings --symbols TICKER).')
    bullets = '\n'.join(f'- [{i}] {c["section"] or c["doc_type"]}: {c["content"][:280]}…'
                        for i, c in enumerate(chunks[:4], start=1))
    return f'{reason}\n\nMost relevant filing passages:\n{bullets}'


def _answer(question, chunks, strat, user, symbol, signal):
    prompt = (f'Question: {question}\n\nTicker: {symbol or "any"}\n\n'
              f'Strategy outputs (JSON):\n{_compact_strategies(strat)}\n\n'
              f'Filing excerpts:\n{_format_excerpts(chunks)}')
    t0 = time.time()
    try:
        text, used = llm.chat(SYSTEM_PROMPT, prompt), True
    except llm.LLMUnavailable as e:
        text, used = _fallback_answer(chunks, str(e)), False
    latency = int((time.time() - t0) * 1000)
    q = RagQuery.objects.create(user=user, signal=signal, symbol=symbol or '', question=question,
                                answer=text, chunk_ids=[c['chunk_id'] for c in chunks],
                                model=config.OLLAMA_MODEL if used else '', latency_ms=latency)
    for i, c in enumerate(chunks, start=1):
        c['ref'] = i
        c['excerpt'] = c.pop('content')
    return {'id': q.id, 'question': question, 'answer': text, 'llm_used': used,
            'model': config.OLLAMA_MODEL if used else None, 'latency_ms': latency,
            'sources': chunks, 'strategies': strat}


def ask(question, symbol=None, user=None, signal=None, k=None, with_strategies=True):
    symbol = (symbol or (signal.stock if signal else '') or '').upper() or None
    chunks = retrieval.search(question, symbol=symbol, k=k)
    strat = strategies.run_all(symbol, signal=signal, user=user) if (symbol and with_strategies) else None
    return _answer(question, chunks, strat, user, symbol, signal)


def signal_brief(signal, user=None, question=None, effective_date=None):
    symbol = signal.stock.upper()
    question = question or (
        f'{signal.title}. Given this {signal.get_signal_type_display().lower()} signal, how do the pivot '
        f'levels, the next-day prediction and the risk clauses in {symbol}\'s filings line up for its '
        f'near-term move, and does the company look like it meets index size and liquidity rules?')
    # Three targeted searches cover the parts of the core question
    risks = retrieval.search(f'{symbol} risk factors that could hurt the share price, liquidity or demand',
                             symbol=symbol, k=4, include_index_docs=False)
    liquidity = retrieval.search(f'{symbol} market capitalization public float shares outstanding trading '
                                 f'volume profitability net income', symbol=symbol, k=3, include_index_docs=False)
    rules = retrieval.search('index eligibility criteria market capitalization liquidity float '
                             'profitability addition deletion', symbol=symbol, k=2, doc_types=['methodology'])
    chunks = retrieval.merge(risks, liquidity, rules, limit=8)
    strat = strategies.run_all(symbol, signal=signal, user=user, effective_date=effective_date)
    return _answer(question, chunks, strat, user, symbol, signal)
