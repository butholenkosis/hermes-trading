"""
Export small CSV samples of every dataset, for the submission and the README.

    python manage.py export_samples                 # writes <repo>/database/samples/*.csv
    python manage.py export_samples --rows 100

Only seeded demo accounts (…@hermes.test) are exported; real users, password
hashes and tokens are never written. Embeddings are shortened to their first
8 of 384 dimensions so the files stay readable.
"""
import csv
import json
from pathlib import Path

from django.core.management.base import BaseCommand
from django.db.models import Q

from trading_app.models import (DocChunk, Document, Holding, PortfolioSnapshot, PriceBar, RagQuery, Signal,
                                StockSnapshot, StrategyMetrics, Transaction, User)

OUT = Path(__file__).resolve().parents[5] / 'database' / 'samples'
SEED = '@hermes.test'


def _write(path, rows, fields):
    with path.open('w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow({k: (json.dumps(v, default=str) if isinstance(v, (dict, list)) else v) for k, v in r.items()})
    return len(rows)


class Command(BaseCommand):
    help = 'Write CSV samples of each table to database/samples/'

    def add_arguments(self, p):
        p.add_argument('--rows', type=int, default=50)
        p.add_argument('--out', default=str(OUT))

    def handle(self, *a, **o):
        n, out = o['rows'], Path(o['out'])
        out.mkdir(parents=True, exist_ok=True)
        seeded = User.objects.filter(email__endswith=SEED)
        first = seeded.order_by('id').first()

        # Real data -------------------------------------------------------------
        prices = list(PriceBar.objects.filter(symbol__in=['AAPL', 'NVDA']).order_by('symbol', '-date')
                      .values('symbol', 'date', 'open', 'high', 'low', 'close', 'volume')[:n])
        docs = list(Document.objects.values('id', 'symbol', 'doc_type', 'title', 'filed_date', 'source_url', 'source_id'))
        chunks = []
        for c in DocChunk.objects.order_by('document_id', 'chunk_index')[:n]:
            chunks.append({'id': c.id, 'document_id': c.document_id, 'symbol': c.symbol, 'chunk_index': c.chunk_index,
                           'section': c.section, 'token_count': c.token_count, 'content': c.content,
                           'embedding_first8': [round(float(x), 4) for x in list(c.embedding)[:8]]})

        # Simulated data (seeded demo users only) --------------------------------
        users = list(seeded.order_by('id').values('id', 'email', 'username', 'name', 'userid', 'balance', 'role', 'date_joined'))
        txns = list(Transaction.objects.filter(user__in=seeded).order_by('user_id', 'date')
                    .values('id', 'user_id', 'transaction_type', 'debit', 'credit', 'balance_after', 'description', 'date')[:n])
        holds = list(Holding.objects.filter(user__in=seeded).order_by('user_id', 'stock')
                     .values('id', 'user_id', 'stock', 'quantity', 'buying_price', 'current_price', 'date_purchased')[:n])
        sigs = list(Signal.objects.filter(user__in=seeded).order_by('user_id', '-created_at')
                    .values('id', 'user_id', 'stock', 'signal_type', 'action', 'title', 'index_name', 'current_price',
                            'is_read', 'is_active', 'created_at')[:n])
        snaps = list(PortfolioSnapshot.objects.filter(user=first).order_by('-timestamp')
                     .values('id', 'user_id', 'timestamp', 'total_value', 'cash_balance', 'holdings_value')[:n]) if first else []
        ssnaps = list(StockSnapshot.objects.filter(user=first).order_by('-timestamp')
                      .values('id', 'user_id', 'stock', 'timestamp', 'quantity', 'current_price', 'current_value')[:n]) if first else []

        # Application output ------------------------------------------------------
        metrics = list(StrategyMetrics.objects.order_by('-created_at')
                       .values('id', 'symbol', 'strategy', 'output_signal', 'confidence', 'target_price', 'risk_rating',
                               'payload', 'created_at')[:n])
        queries = list(RagQuery.objects.filter(Q(user__isnull=True) | Q(user__in=seeded)).order_by('-created_at')
                       .values('id', 'symbol', 'question', 'answer', 'chunk_ids', 'model', 'latency_ms', 'created_at')[:n])

        files = [
            ('price_bar.csv', prices, ['symbol', 'date', 'open', 'high', 'low', 'close', 'volume']),
            ('rag_document.csv', docs, ['id', 'symbol', 'doc_type', 'title', 'filed_date', 'source_url', 'source_id']),
            ('doc_chunk.csv', chunks, ['id', 'document_id', 'symbol', 'chunk_index', 'section', 'token_count', 'content', 'embedding_first8']),
            ('sim_users.csv', users, ['id', 'email', 'username', 'name', 'userid', 'balance', 'role', 'date_joined']),
            ('sim_transactions.csv', txns, ['id', 'user_id', 'transaction_type', 'debit', 'credit', 'balance_after', 'description', 'date']),
            ('sim_holdings.csv', holds, ['id', 'user_id', 'stock', 'quantity', 'buying_price', 'current_price', 'date_purchased']),
            ('sim_signals.csv', sigs, ['id', 'user_id', 'stock', 'signal_type', 'action', 'title', 'index_name', 'current_price', 'is_read', 'is_active', 'created_at']),
            ('sim_portfolio_snapshot.csv', snaps, ['id', 'user_id', 'timestamp', 'total_value', 'cash_balance', 'holdings_value']),
            ('sim_stock_snapshot.csv', ssnaps, ['id', 'user_id', 'stock', 'timestamp', 'quantity', 'current_price', 'current_value']),
            ('strategy_metrics.csv', metrics, ['id', 'symbol', 'strategy', 'output_signal', 'confidence', 'target_price', 'risk_rating', 'payload', 'created_at']),
            ('rag_query.csv', queries, ['id', 'symbol', 'question', 'answer', 'chunk_ids', 'model', 'latency_ms', 'created_at']),
        ]
        for name, rows, fields in files:
            k = _write(out / name, rows, fields)
            self.stdout.write(f'  {name:28s} {k:>4} rows')
        self.stdout.write(self.style.SUCCESS(f'Samples written to {out}'))
