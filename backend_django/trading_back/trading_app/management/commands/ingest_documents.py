"""
Ingest local files: index methodology PDFs, index announcements, Kaggle text, etc.

    python manage.py ingest_documents docs/sp-us-indices-methodology.pdf --doc-type methodology
    python manage.py ingest_documents docs/announcements/ --doc-type announcement
    python manage.py ingest_documents notes/pltr_addition.txt --symbol PLTR --doc-type announcement

Index-wide documents (no --symbol) are searched alongside every ticker.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from trading_app.models import Document
from trading_app.rag import ingest

TYPES = [t for t, _ in Document.DOC_TYPES]
EXTS = {'.pdf', '.txt', '.md', '.htm', '.html'}


class Command(BaseCommand):
    help = 'Ingest local PDF/HTML/TXT/MD files into doc_chunk'

    def add_arguments(self, p):
        p.add_argument('paths', nargs='+', help='Files or folders')
        p.add_argument('--doc-type', default='other', choices=TYPES)
        p.add_argument('--symbol', default='', help='Ticker the file is about; omit for index-wide docs')
        p.add_argument('--max-chunks', type=int, default=None)
        p.add_argument('--replace', action='store_true')

    def handle(self, *a, **o):
        files = []
        for raw in o['paths']:
            path = Path(raw)
            if path.is_dir():
                files += sorted(f for f in path.rglob('*') if f.suffix.lower() in EXTS)
            elif path.exists():
                files.append(path)
            else:
                raise CommandError(f'Not found: {raw}')
        for f in files:
            try:
                doc, created, n = ingest.ingest_file(f, symbol=o['symbol'], doc_type=o['doc_type'],
                                                     max_chunks=o['max_chunks'], replace=o['replace'])
                self.stdout.write(f'  {f.name}: {n} chunks' if created else f'  {f.name}: already stored')
            except Exception as e:
                self.stdout.write(self.style.WARNING(f'  {f.name}: FAILED - {e}'))
