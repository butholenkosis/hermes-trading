"""
Ask the RAG pipeline from the terminal (handy for testing and for the demo).

    python manage.py rag_ask "What supply chain risks does Apple describe?" --symbol AAPL
    python manage.py rag_ask "..." --symbol NVDA --no-llm      # retrieval only
"""
import json

from django.core.management.base import BaseCommand

from trading_app.rag import retrieval, service


class Command(BaseCommand):
    help = 'Ask a question against the ingested filings'

    def add_arguments(self, p):
        p.add_argument('question')
        p.add_argument('--symbol')
        p.add_argument('-k', type=int, default=6)
        p.add_argument('--no-llm', action='store_true', help='Only show retrieved chunks')
        p.add_argument('--json', action='store_true')

    def handle(self, *a, **o):
        if o['no_llm']:
            for r in retrieval.search(o['question'], symbol=o['symbol'], k=o['k']):
                self.stdout.write(f"[{r['similarity']:.3f}] {r['symbol']} {r['doc_type']} {r['section']}\n"
                                  f"    {r['content'][:300]}\n")
            return
        res = service.ask(o['question'], symbol=o['symbol'], k=o['k'])
        if o['json']:
            self.stdout.write(json.dumps(res, default=str, indent=2))
            return
        self.stdout.write(res['answer'] + '\n')
        for s in res['sources']:
            self.stdout.write(f"  [{s['ref']}] {s['symbol']} {s['doc_type']} {s['filed_date']} "
                              f"{s['section']} (similarity {s['similarity']})")
