"""
Minimal SEC EDGAR client (no API key needed).

SEC asks every client to send a User-Agent naming who you are, e.g.
    SEC_USER_AGENT="QuantLens student project yourname@school.edu"
and to stay under 10 requests/second. Downloads are cached in
trading_app/data/sec_cache/ so re-running ingestion does not hit SEC again.
"""
import json
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from . import config

CACHE_DIR = Path(__file__).resolve().parent.parent / 'data' / 'sec_cache'
TICKERS_URL = 'https://www.sec.gov/files/company_tickers.json'
SUBMISSIONS_URL = 'https://data.sec.gov/submissions/CIK{cik:010d}.json'
ARCHIVE_URL = 'https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}'

_last_request = 0.0


class EdgarError(Exception):
    pass


@dataclass
class Filing:
    symbol: str
    company: str
    cik: int
    form: str
    accession: str
    filed: str        # YYYY-MM-DD
    report_date: str
    primary_doc: str

    @property
    def url(self):
        return ARCHIVE_URL.format(cik=self.cik, acc=self.accession.replace('-', ''), doc=self.primary_doc)


def _get(url, as_json=False):
    global _last_request
    if not config.SEC_USER_AGENT:
        raise EdgarError('Set SEC_USER_AGENT in .env, e.g. SEC_USER_AGENT="QuantLens project you@school.edu"')
    for attempt in range(4):
        wait = 0.15 - (time.time() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.time()
        r = requests.get(url, headers={'User-Agent': config.SEC_USER_AGENT,
                                       'Accept-Encoding': 'gzip, deflate'}, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(2 ** attempt)
            continue
        if r.status_code != 200:
            raise EdgarError(f'SEC returned HTTP {r.status_code} for {url}')
        return r.json() if as_json else r.text
    raise EdgarError(f'SEC kept rate-limiting {url}; try again in a minute')


def _cached(name, url, as_json=False, max_age_days=None):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = CACHE_DIR / name
    fresh = path.exists() and (max_age_days is None or
                               time.time() - path.stat().st_mtime < max_age_days * 86400)
    if fresh:
        text = path.read_text(encoding='utf-8')
        return json.loads(text) if as_json else text
    data = _get(url, as_json=as_json)
    path.write_text(json.dumps(data) if as_json else data, encoding='utf-8')
    return data


def ticker_to_cik(symbol):
    data = _cached('company_tickers.json', TICKERS_URL, as_json=True, max_age_days=30)
    for row in data.values():
        if row['ticker'].upper() == symbol.upper():
            return int(row['cik_str']), row['title']
    return None, None


def list_filings(symbol, forms=('10-K', '10-Q'), per_form=1):
    """Most recent filings of each form for a ticker. ETFs have none and return []."""
    cik, company = ticker_to_cik(symbol)
    if cik is None:
        return []
    sub = _cached(f'submissions_{cik}.json', SUBMISSIONS_URL.format(cik=cik), as_json=True, max_age_days=1)
    recent = sub.get('filings', {}).get('recent', {})
    out, counts = [], {f: 0 for f in forms}
    for i, form in enumerate(recent.get('form', [])):
        if form in counts and counts[form] < per_form:
            counts[form] += 1
            out.append(Filing(symbol.upper(), company, cik, form, recent['accessionNumber'][i],
                              recent['filingDate'][i], recent.get('reportDate', [''])[i] or '',
                              recent['primaryDocument'][i]))
        if all(c >= per_form for c in counts.values()):
            break
    return out


def fetch_filing_html(filing):
    return _cached(f'{filing.accession}.html', filing.url)
