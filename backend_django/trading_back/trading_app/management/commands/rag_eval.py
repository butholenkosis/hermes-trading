"""
Evaluate the RAG layer and the vector index for the final report.

    python manage.py rag_eval                     # full run (~5-10 min on a laptop)
    python manage.py rag_eval --llm-n 0           # skip LLM answers
    python manage.py rag_eval --scale-n 0         # skip the synthetic HNSW scale test

Writes backend_django/db_assignment/rag_eval_results.json and prints a summary.

What it measures
  1. Retrieval quality on labeled AAPL / NVDA questions: Hit@1, Hit@3, Hit@5, MRR@5, P@5
     for pgvector semantic search vs. Postgres full-text (keyword) search, plus
     ticker accuracy when no ticker filter is given.
  2. Latency: query embedding, vector search, full-text search, LLM answer.
  3. Answer grounding: share of LLM answers with valid [n] citations.
  4. HNSW vs exact search on the real chunks: recall@5 and execution time.
  5. Synthetic scale test (default 20,000 random 384-dim vectors): HNSW build time,
     index size, recall@10 and latency at several hnsw.ef_search values vs exact scan.
  6. Storage: table and index sizes.

A retrieved chunk counts as relevant when it comes from one of the expected filing
sections (e.g. Item 1A) AND contains at least one expected keyword.
"""
import json
import re
import statistics
import time
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Count

from trading_app.models import DocChunk, Document, StrategyMetrics
from trading_app.rag import config, llm, retrieval
from trading_app.rag.embeddings import backend_name, embed_query

OUT = Path(__file__).resolve().parents[4] / 'db_assignment' / 'rag_eval_results.json'

# (ticker, question, expected section codes, expected keywords)
GOLD = [
    ('AAPL', 'What does Apple say about its dependence on outsourcing partners in Asia for manufacturing?',
     {'1A'}, ['asia', 'outsourcing', 'manufactur']),
    ('AAPL', 'What risks does Apple describe from tariffs and international trade restrictions?',
     {'1A', '7', '2'}, ['tariff', 'trade']),
    ('AAPL', 'How does Apple describe single-source components and supply shortages?',
     {'1A', '1'}, ['single', 'sole', 'shortage', 'limited source']),
    ('AAPL', 'What competition risks does Apple highlight for its products and services?',
     {'1A', '1'}, ['competit']),
    ('AAPL', 'What does management say drove changes in net sales by product category?',
     {'7', '2'}, ['net sales', 'iphone', 'services']),
    ('AAPL', 'How is Apple exposed to foreign currency exchange rate risk?',
     {'1A', '7A', '7', '2'}, ['foreign currency', 'exchange rate']),
    ('AAPL', 'What does Apple say about share repurchases and dividends?',
     {'5', '7', '2'}, ['repurchase', 'dividend']),
    ('AAPL', 'What legal and regulatory risks related to the App Store does Apple describe?',
     {'1A', '7', '2'}, ['app store', 'regulat', 'digital markets']),
    ('NVDA', 'What does NVIDIA say about U.S. export controls on its products to China?',
     {'1A', '7', '2'}, ['export', 'china']),
    ('NVDA', 'How dependent is NVIDIA on a limited number of customers?',
     {'1A', '7', '2'}, ['customer']),
    ('NVDA', 'Which manufacturing and supply chain partners does NVIDIA rely on?',
     {'1A', '1'}, ['tsmc', 'taiwan', 'foundr', 'third-party', 'manufactur', 'supplier']),
    ('NVDA', 'What drove growth in NVIDIA Data Center revenue?',
     {'7', '2'}, ['data center']),
    ('NVDA', 'What competition does NVIDIA face in its markets?',
     {'1', '1A'}, ['competit']),
    ('NVDA', 'How does NVIDIA describe risks from demand volatility and product transitions?',
     {'1A', '7', '2'}, ['demand', 'transition']),
]

_SEC = re.compile(r'item\s+(\d{1,2}[a-c]?)', re.I)
K = 5


def _code(section):
    m = _SEC.search(section or '')
    return m.group(1).upper() if m else ''


def _relevant(row, sections, keywords):
    text = (row['content'] if 'content' in row else row.get('excerpt', '')).lower()
    return _code(row['section']) in sections and any(k in text for k in keywords)


def _rank_metrics(rel_flags):
    first = next((i for i, r in enumerate(rel_flags) if r), None)
    return {
        'hit@1': float(first is not None and first < 1),
        'hit@3': float(first is not None and first < 3),
        'hit@5': float(first is not None and first < 5),
        'mrr@5': 1.0 / (first + 1) if first is not None else 0.0,
        'p@5': sum(rel_flags[:K]) / K,
    }


def _mean(rows, key):
    return round(statistics.mean(r[key] for r in rows), 3) if rows else None


def _pct(values, p):
    if not values:
        return None
    s = sorted(values)
    return round(s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))], 2)


def _vec(v):
    return '[' + ','.join(f'{x:.7f}' for x in v) + ']'


def _fts_search(question, symbol, k=K):
    """Keyword baseline: Postgres full-text search, OR of the question's lexemes, ranked by ts_rank."""
    sql = """
        WITH q AS (SELECT replace(plainto_tsquery('english', %s)::text, '&', '|')::tsquery AS tq)
        SELECT c.id, c.symbol, c.section, c.content
        FROM doc_chunk c, q
        WHERE c.symbol = %s AND to_tsvector('english', c.content) @@ q.tq
        ORDER BY ts_rank(to_tsvector('english', c.content), q.tq) DESC
        LIMIT %s"""
    with connection.cursor() as cur:
        cur.execute(sql, [question, symbol, k])
        return [dict(chunk_id=r[0], symbol=r[1], section=r[2], content=r[3]) for r in cur.fetchall()]


def _explain_ms(cur, sql, params):
    cur.execute('EXPLAIN (ANALYZE, FORMAT JSON) ' + sql, params)
    plan = cur.fetchone()[0]
    plan = plan[0] if isinstance(plan, list) else json.loads(plan)[0]
    return plan['Execution Time'], plan['Plan']


def _uses_index(plan, name):
    if plan.get('Index Name') == name:
        return True
    return any(_uses_index(p, name) for p in plan.get('Plans', []))


class Command(BaseCommand):
    help = 'Evaluate retrieval, answers and the pgvector index; writes rag_eval_results.json'

    def add_arguments(self, p):
        p.add_argument('--llm-n', type=int, default=6, help='How many questions to answer with the LLM')
        p.add_argument('--scale-n', type=int, default=20000, help='Synthetic vectors for the HNSW scale test (0 = skip)')
        p.add_argument('--out', default=str(OUT))

    def handle(self, *a, **o):
        res = {'embedding_model': backend_name(), 'llm_model': config.OLLAMA_MODEL,
               'corpus': self.corpus()}
        self.say(f"Corpus: {res['corpus']['documents']} documents, {res['corpus']['chunks']} chunks")

        tickers = set(DocChunk.objects.values_list('symbol', flat=True).distinct())
        gold = [g for g in GOLD if g[0] in tickers]
        skipped = sorted({g[0] for g in GOLD} - tickers)
        if skipped:
            self.say(f'Skipping questions for {skipped}: not ingested (run ingest_filings --symbols {" ".join(skipped)})')
        if not gold:
            self.stderr.write('No AAPL/NVDA filings ingested; nothing to evaluate.')
            return

        res['retrieval'] = self.eval_retrieval(gold)
        res['llm'] = self.eval_llm(gold[:o['llm_n']]) if o['llm_n'] else None
        res['hnsw_real'] = self.eval_hnsw_real(gold)
        res['hnsw_scale'] = self.eval_scale(o['scale_n']) if o['scale_n'] else None
        res['storage'] = self.storage()
        res['strategy_metrics'] = list(StrategyMetrics.objects.values('strategy', 'output_signal')
                                       .order_by('strategy', 'output_signal')
                                       .annotate(n=Count('id')))

        out = Path(o['out'])
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=2, default=str))
        self.stdout.write(self.style.SUCCESS(f'\nSaved {out}'))

    def say(self, msg):
        self.stdout.write(msg)

    # ------------------------------------------------------------------
    def corpus(self):
        docs = list(Document.objects.values('symbol', 'doc_type', 'filed_date'))
        by_section = {}
        for s in DocChunk.objects.values_list('section', flat=True):
            c = _code(s) or 'other'
            by_section[c] = by_section.get(c, 0) + 1
        words = [w for w in DocChunk.objects.values_list('token_count', flat=True)]
        return {'documents': len(docs), 'chunks': DocChunk.objects.count(), 'docs': docs,
                'chunks_by_section': dict(sorted(by_section.items(), key=lambda x: -x[1])),
                'words_per_chunk': {'mean': round(statistics.mean(words), 1) if words else None,
                                    'median': statistics.median(words) if words else None,
                                    'min': min(words) if words else None, 'max': max(words) if words else None}}

    def eval_retrieval(self, gold):
        self.say(f'\n[1/5] Retrieval on {len(gold)} labeled questions (vector vs keyword)...')
        embed_query('warm up')  # load the model before timing
        vec_rows, fts_rows, nofilter = [], [], []
        t_embed, t_vec, t_fts = [], [], []
        per_q = []
        for sym, q, secs, kws in gold:
            t0 = time.perf_counter(); embed_query(q); t_embed.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter()
            hits = retrieval.search(q, symbol=sym, k=K, include_index_docs=False, max_distance=2.0)
            t_vec.append((time.perf_counter() - t0) * 1000)
            t0 = time.perf_counter(); fts = _fts_search(q, sym); t_fts.append((time.perf_counter() - t0) * 1000)
            all_hits = retrieval.search(q, symbol=None, k=K, max_distance=2.0)

            vm = _rank_metrics([_relevant(h, secs, kws) for h in hits] + [False] * (K - len(hits)))
            fm = _rank_metrics([_relevant(h, secs, kws) for h in fts] + [False] * (K - len(fts)))
            nofilter.append(sum(h['symbol'] == sym for h in all_hits) / max(len(all_hits), 1))
            vec_rows.append(vm); fts_rows.append(fm)
            per_q.append({'ticker': sym, 'question': q, 'vector': vm, 'keyword': fm,
                          'top_sections': [h['section'][:60] for h in hits[:3]],
                          'top_similarity': hits[0]['similarity'] if hits else None,
                          'ticker_accuracy_no_filter': nofilter[-1]})
            self.say(f"  {sym} vec hit@5={vm['hit@5']:.0f} mrr={vm['mrr@5']:.2f} | kw hit@5={fm['hit@5']:.0f} "
                     f"| sim={hits[0]['similarity'] if hits else 0:.2f} | {q[:55]}")

        summary = {m: {'vector': _mean(vec_rows, m), 'keyword': _mean(fts_rows, m)}
                   for m in ['hit@1', 'hit@3', 'hit@5', 'mrr@5', 'p@5']}
        summary['ticker_accuracy_without_filter'] = round(statistics.mean(nofilter), 3)
        summary['mean_top1_similarity'] = round(statistics.mean(p['top_similarity'] or 0 for p in per_q), 3)
        lat = {'embed_ms': t_embed, 'vector_search_ms': t_vec, 'keyword_search_ms': t_fts}
        latency = {k: {'median': _pct(v, 50), 'p95': _pct(v, 95)} for k, v in lat.items()}
        for m in ['hit@1', 'hit@5', 'mrr@5', 'p@5']:
            self.say(f"  {m:6s} vector={summary[m]['vector']}  keyword={summary[m]['keyword']}")
        self.say(f"  ticker accuracy with no filter: {summary['ticker_accuracy_without_filter']}")
        self.say(f"  latency median ms: embed={latency['embed_ms']['median']} vector={latency['vector_search_ms']['median']} "
                 f"keyword={latency['keyword_search_ms']['median']}")
        return {'k': K, 'n_questions': len(gold), 'summary': summary, 'latency': latency, 'per_question': per_q}

    def eval_llm(self, gold):
        from trading_app.rag import service
        self.say(f'\n[2/5] LLM answers for {len(gold)} questions with {config.OLLAMA_MODEL}...')
        if not llm.status()['reachable']:
            self.say('  Ollama not reachable, skipped')
            return {'skipped': 'ollama not reachable'}
        rows = []
        for sym, q, secs, kws in gold:
            r = service.ask(q, symbol=sym, with_strategies=False)
            refs = [int(x) for x in re.findall(r'\[(\d+)\]', r['answer'])]
            n_src = len(r['sources'])
            sentences = [s for s in re.split(r'(?<=[.!?])\s+', r['answer']) if len(s.split()) > 4]
            cited = [s for s in sentences if re.search(r'\[\d+\]', s)]
            rows.append({'ticker': sym, 'question': q, 'llm_used': r['llm_used'],
                         'latency_s': round(r['latency_ms'] / 1000, 1),
                         'has_citation': bool(refs),
                         'citations_valid': bool(refs) and all(1 <= x <= n_src for x in refs),
                         'cited_sentence_share': round(len(cited) / max(len(sentences), 1), 2),
                         'answer_words': len(r['answer'].split())})
            self.say(f"  {rows[-1]['latency_s']:5.1f}s cites={len(set(refs))} valid={rows[-1]['citations_valid']} | {q[:55]}")
        used = [r for r in rows if r['llm_used']]
        lat = [r['latency_s'] for r in used]
        return {'n': len(rows), 'answered_by_llm': len(used),
                'latency_s': {'median': _pct(lat, 50), 'p95': _pct(lat, 95), 'min': min(lat) if lat else None,
                              'max': max(lat) if lat else None},
                'answers_with_citation': round(sum(r['has_citation'] for r in used) / max(len(used), 1), 3),
                'answers_with_only_valid_citations': round(sum(r['citations_valid'] for r in used) / max(len(used), 1), 3),
                'mean_cited_sentence_share': round(statistics.mean(r['cited_sentence_share'] for r in used), 3) if used else None,
                'mean_answer_words': round(statistics.mean(r['answer_words'] for r in used), 1) if used else None,
                'per_question': rows}

    def eval_hnsw_real(self, gold):
        self.say('\n[3/5] HNSW vs exact search on the real chunks...')
        sql = 'SELECT id FROM doc_chunk ORDER BY embedding <=> %s::vector LIMIT 5'
        recalls, t_exact, t_hnsw, used = [], [], [], 0
        with transaction.atomic(), connection.cursor() as cur:
            for _, q, _, _ in gold:
                v = _vec(embed_query(q))
                cur.execute('SET LOCAL enable_indexscan = off'); cur.execute('SET LOCAL enable_bitmapscan = off')
                cur.execute(sql, [v]); exact = [r[0] for r in cur.fetchall()]
                ms, _ = _explain_ms(cur, sql, [v]); t_exact.append(ms)
                cur.execute('SET LOCAL enable_indexscan = on'); cur.execute('SET LOCAL enable_seqscan = off')
                cur.execute(sql, [v]); approx = [r[0] for r in cur.fetchall()]
                ms, plan = _explain_ms(cur, sql, [v]); t_hnsw.append(ms)
                used += _uses_index(plan, 'doc_chunk_embedding_hnsw')
                cur.execute('SET LOCAL enable_seqscan = on')
                recalls.append(len(set(exact) & set(approx)) / max(len(exact), 1))
        out = {'n_queries': len(gold), 'recall@5': round(statistics.mean(recalls), 3),
               'exact_ms_median': _pct(t_exact, 50), 'hnsw_ms_median': _pct(t_hnsw, 50),
               'hnsw_used_in_plans': used}
        self.say(f"  recall@5={out['recall@5']}  exact={out['exact_ms_median']}ms  hnsw={out['hnsw_ms_median']}ms")
        return out

    def eval_scale(self, n):
        self.say(f'\n[4/5] Synthetic scale test: {n:,} random 384-dim vectors...')
        out = {'n_vectors': n, 'dims': 384, 'm': 16, 'ef_construction': 64}
        with connection.cursor() as cur:
            cur.execute('DROP TABLE IF EXISTS eval_vec')
            cur.execute('CREATE TABLE eval_vec (id serial PRIMARY KEY, embedding vector(384))')
            t0 = time.perf_counter()
            cur.execute("""INSERT INTO eval_vec (embedding)
                           SELECT (SELECT array_agg(random() - 0.5) FROM generate_series(1, 384) WHERE g > 0)::vector
                           FROM generate_series(1, %s) g""", [n])
            out['load_s'] = round(time.perf_counter() - t0, 1)
            cur.execute("SET maintenance_work_mem = '512MB'")
            cur.execute('SET max_parallel_maintenance_workers = 0')
            t0 = time.perf_counter()
            cur.execute('CREATE INDEX eval_vec_hnsw ON eval_vec USING hnsw (embedding vector_cosine_ops) '
                        'WITH (m = 16, ef_construction = 64)')
            out['index_build_s'] = round(time.perf_counter() - t0, 1)
            cur.execute('ANALYZE eval_vec')
            cur.execute("SELECT pg_relation_size('eval_vec'), pg_relation_size('eval_vec_hnsw')")
            tbl, idx = cur.fetchone()
            out['table_mb'], out['index_mb'] = round(tbl / 2**20, 1), round(idx / 2**20, 1)
            self.say(f"  loaded in {out['load_s']}s, HNSW built in {out['index_build_s']}s ({out['index_mb']} MB)")

            cur.execute('SELECT embedding::text FROM eval_vec ORDER BY random() LIMIT 20')
            queries = [r[0] for r in cur.fetchall()]
            sql = 'SELECT id FROM eval_vec ORDER BY embedding <=> %s::vector LIMIT 10'
            exact_ids, t_exact = [], []
            with transaction.atomic():
                cur.execute('SET LOCAL enable_indexscan = off')
                for q in queries:
                    cur.execute(sql, [q]); exact_ids.append({r[0] for r in cur.fetchall()})
                    t_exact.append(_explain_ms(cur, sql, [q])[0])
            out['exact'] = {'ms_median': _pct(t_exact, 50), 'ms_p95': _pct(t_exact, 95), 'recall@10': 1.0}
            out['hnsw'] = []
            for ef in (10, 40, 100, 200):
                rec, t = [], []
                with transaction.atomic():
                    cur.execute(f'SET LOCAL hnsw.ef_search = {ef}')
                    for q, ex in zip(queries, exact_ids):
                        cur.execute(sql, [q]); got = {r[0] for r in cur.fetchall()}
                        rec.append(len(got & ex) / 10)
                        t.append(_explain_ms(cur, sql, [q])[0])
                row = {'ef_search': ef, 'recall@10': round(statistics.mean(rec), 3),
                       'ms_median': _pct(t, 50), 'ms_p95': _pct(t, 95)}
                out['hnsw'].append(row)
                self.say(f"  ef_search={ef:3d}  recall@10={row['recall@10']}  {row['ms_median']}ms")
            self.say(f"  exact scan: {out['exact']['ms_median']}ms")
            cur.execute('DROP TABLE eval_vec')
        return out

    def storage(self):
        self.say('\n[5/5] Table and index sizes...')
        tables = ['doc_chunk', 'rag_document', 'price_bar', 'portfolio_snapshot', 'stock_snapshot',
                  'trading_signal', 'trading_transaction', 'strategy_metrics', 'rag_query']
        out = {}
        with connection.cursor() as cur:
            for t in tables:
                cur.execute(f"SELECT count(*), pg_relation_size('{t}'), pg_indexes_size('{t}'), "
                            f"pg_total_relation_size('{t}') FROM {t}")
                n, tbl, idx, total = cur.fetchone()
                out[t] = {'rows': n, 'table_mb': round(tbl / 2**20, 2), 'indexes_mb': round(idx / 2**20, 2),
                          'total_mb': round(total / 2**20, 2)}
            cur.execute("SELECT pg_relation_size('doc_chunk_embedding_hnsw')")
            out['doc_chunk_embedding_hnsw_mb'] = round(cur.fetchone()[0] / 2**20, 2)
        for t, v in out.items():
            if isinstance(v, dict):
                self.say(f"  {t:22s} rows={v['rows']:>8,}  total={v['total_mb']} MB")
        return out
