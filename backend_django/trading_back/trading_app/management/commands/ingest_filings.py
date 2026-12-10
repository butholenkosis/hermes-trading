"""
Download recent 10-K / 10-Q filings from SEC EDGAR, chunk, embed and store them.

    python manage.py ingest_filings --symbols AAPL NVDA PLTR
    python manage.py ingest_filings --universe                  # every ticker in price_bar
    python manage.py ingest_filings --symbols TSLA --forms 10-K 10-Q 8-K --per-form 2
    python manage.py ingest_filings --symbols AAPL --all-sections --replace

Needs SEC_USER_AGENT in .env. Re-running skips filings already stored.
"""
from django.core.management.base import BaseCommand, CommandError

from trading_app.models import PriceBar
from trading_app.rag import ingest
from trading_app.rag.embeddings import backend_name


class Command(BaseCommand):
    help = 'Ingest SEC EDGAR filings into doc_chunk (pgvector)'

    def add_arguments(self, p):
        p.add_argument('--symbols', nargs='+', default=[])
        p.add_argument('--universe', action='store_true', help='All tickers that have price_bar rows')
        p.add_argument('--forms', nargs='+', default=['10-K', '10-Q'])
        p.add_argument('--per-form', type=int, default=1, help='How many of each form, newest first')
        p.add_argument('--max-chunks', type=int, default=150, help='Cap per filing')
        p.add_argument('--all-sections', action='store_true',
                       help='Embed the whole filing, not just Business / Risk Factors / MD&A / Market')
        p.add_argument('--replace', action='store_true', help='Re-ingest filings already stored')

    def handle(self, *a, **o):
        symbols = [s.upper() for s in o['symbols']]
        if o['universe']:
            symbols += list(PriceBar.objects.values_list('symbol', flat=True).distinct())
        symbols = sorted(set(symbols))
        if not symbols:
            raise CommandError('Give --symbols or --universe')
        self.stdout.write(f'Embedding model: {backend_name()}')
        self.stdout.write(f'Ingesting {", ".join(o["forms"])} for {len(symbols)} tickers...')
        s = ingest.ingest_edgar(symbols, forms=tuple(o['forms']), per_form=o['per_form'],
                                sections=None if o['all_sections'] else 'default',
                                max_chunks=o['max_chunks'], replace=o['replace'], log=self.stdout.write)
        self.stdout.write(self.style.SUCCESS(f'Stored {s["documents"]} filings, {s["chunks"]} chunks.'))
        if s['skipped']:
            self.stdout.write(f'No filings (ETFs etc.): {", ".join(s["skipped"])}')
        for e in s['errors']:
            self.stdout.write(self.style.WARNING(e))
