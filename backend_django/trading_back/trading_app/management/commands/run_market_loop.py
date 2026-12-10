"""
The background inference loop from the proposal.

Each pass:
  1. pulls the latest daily bars from yfinance into price_bar and updates holding prices
  2. turns rows in data/index_events.csv into index addition/removal Signals for every user
  3. runs the strategies per symbol (logged to strategy_metrics) and emits
     volume-spike and pivot-breakout Signals to users who hold that stock

    python manage.py run_market_loop --once
    python manage.py run_market_loop --interval 300          # every 5 minutes until Ctrl+C
    python manage.py run_market_loop --once --no-fetch       # use stored prices only
"""
import csv
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand
from django.utils import timezone

from trading_app.ml_models.index_rebalancing import IndexRebalancingStrategy
from trading_app.models import Holding, PriceBar, Signal, User
from trading_app.rag import strategies

EVENTS_CSV = Path(__file__).resolve().parents[2] / 'data' / 'index_events.csv'
_index = IndexRebalancingStrategy()


def _dec(x):
    return Decimal(str(round(float(x), 4)))


class Command(BaseCommand):
    help = 'Refresh prices, run strategies and emit Signal rows'

    def add_arguments(self, p):
        p.add_argument('--once', action='store_true')
        p.add_argument('--interval', type=int, default=300, help='Seconds between passes')
        p.add_argument('--no-fetch', action='store_true', help='Do not call yfinance')
        p.add_argument('--symbols', nargs='+', default=[], help='Extra tickers to watch')
        p.add_argument('--events', default=str(EVENTS_CSV))

    def handle(self, *a, **o):
        while True:
            self.run_pass(o)
            if o['once']:
                return
            self.stdout.write(f'Sleeping {o["interval"]}s (Ctrl+C to stop)')
            time.sleep(o['interval'])

    def run_pass(self, o):
        t0 = time.time()
        events = self.read_events(o['events'])
        held = set(Holding.objects.values_list('stock', flat=True))
        symbols = sorted(held | {e['symbol'] for e in events} | {s.upper() for s in o['symbols']})
        self.stdout.write(f'[{timezone.now():%H:%M:%S}] {len(symbols)} symbols, {len(events)} index events')
        if symbols and not o['no_fetch']:
            self.refresh_prices(symbols)
        created = self.index_event_signals(events) + self.strategy_signals(symbols)
        self.stdout.write(self.style.SUCCESS(f'  {created} new signals in {time.time() - t0:.1f}s'))

    # 1. prices -------------------------------------------------------------
    def refresh_prices(self, symbols):
        try:
            import yfinance as yf
            raw = yf.download(symbols, period='5d', interval='1d', group_by='ticker',
                              auto_adjust=False, threads=True, progress=False)
        except Exception as e:
            self.stdout.write(self.style.WARNING(f'  yfinance failed: {e}'))
            return
        n = 0
        for sym in symbols:
            try:
                df = (raw[sym] if len(symbols) > 1 else raw).dropna(how='all')
            except KeyError:
                continue
            if hasattr(df.columns, 'levels'):
                df.columns = df.columns.get_level_values(-1)
            for idx, r in df.iterrows():
                if r.isna().any():
                    continue
                PriceBar.objects.update_or_create(symbol=sym, date=idx.date(), defaults=dict(
                    open=_dec(r['Open']), high=_dec(r['High']), low=_dec(r['Low']),
                    close=_dec(r['Close']), volume=int(r['Volume'])))
                n += 1
            if len(df):
                Holding.objects.filter(stock=sym).update(current_price=_dec(df['Close'].iloc[-1]))
        self.stdout.write(f'  refreshed {n} price bars')

    # 2. index events -------------------------------------------------------
    def read_events(self, path):
        path = Path(path)
        if not path.exists():
            return []
        out = []
        with path.open(newline='') as fh:
            for row in csv.DictReader(fh):
                try:
                    out.append({'symbol': row['symbol'].strip().upper(), 'index': row['index_name'].strip(),
                                'event_type': row['event_type'].strip().upper(),
                                'announced': date.fromisoformat(row['announcement_date'].strip()),
                                'effective': date.fromisoformat(row['effective_date'].strip()),
                                'source': (row.get('source_url') or '').strip()})
                except (KeyError, ValueError):
                    self.stdout.write(self.style.WARNING(f'  bad row in {path.name}: {row}'))
        return out

    def index_event_signals(self, events):
        today = date.today()
        users = list(User.objects.filter(is_active=True))
        created = 0
        for e in events:
            if not (e['announced'] <= today <= e['effective'] + timedelta(days=3)):
                continue  # only live events
            last = PriceBar.objects.filter(symbol=e['symbol']).order_by('-date').first()
            price = float(last.close) if last else None
            verb = 'added to' if e['event_type'] == 'ADD' else 'removed from'
            title = f"{e['symbol']} to be {verb} the {e['index']}"
            analysis = _index.analyze_event(e['symbol'], 'ADD' if e['event_type'] == 'ADD' else 'DELETE',
                                            e['announced'].isoformat(), e['effective'].isoformat(),
                                            price or 0.0, e['index']) if price else {}
            action = {'BUY': 'buy', 'SELL': 'sell', 'SHORT': 'sell', 'HOLD': 'hold'}.get(
                analysis.get('action'), 'watch')
            desc = (f"Announced {e['announced']:%b %d}, effective {e['effective']:%b %d}. "
                    f"{analysis.get('rationale', '')}").strip()
            for u in users:
                if Signal.objects.filter(user=u, stock=e['symbol'], title=title).exists():
                    continue
                Signal.objects.create(
                    user=u, stock=e['symbol'], title=title, description=desc, index_name=e['index'],
                    signal_type='index_addition' if e['event_type'] == 'ADD' else 'index_removal',
                    action=action, current_price=_dec(price) if price else None)
                created += 1
        return created

    # 3. strategy-driven signals ---------------------------------------------
    def strategy_signals(self, symbols):
        created = 0
        since = timezone.now() - timedelta(hours=24)
        for sym in symbols:
            res = strategies.run_all(sym, fetch_market_cap=False, allow_fetch=False)
            if 'pivot' not in res:
                continue
            holders = User.objects.filter(holdings__stock=sym, is_active=True).distinct()
            price = res['pivot']['current_price']
            candidates = []
            ratio = res['volume'].get('ratio') or 0
            if ratio >= 2:
                candidates.append(('volume_spike', 'watch', f'{sym} volume spike ({ratio}x average)',
                                   f"Volume {res['volume']['latest']:,} vs 20-day average "
                                   f"{res['volume']['avg_20d']:,}. Next-day model: "
                                   f"{res['next_day']['prediction']} ({res['next_day']['confidence']}%)."))
            if res['pivot']['signal'] in ('STRONG_BUY', 'STRONG_SELL'):
                buy = res['pivot']['signal'] == 'STRONG_BUY'
                candidates.append(('price_target', 'buy' if buy else 'sell',
                                   f"{sym} broke {'above R2' if buy else 'below S2'}", res['pivot']['description']))
            for u in holders:
                for stype, action, title, desc in candidates:
                    if Signal.objects.filter(user=u, stock=sym, signal_type=stype, created_at__gte=since).exists():
                        continue
                    Signal.objects.create(user=u, stock=sym, signal_type=stype, action=action, title=title,
                                          description=desc, current_price=_dec(price))
                    created += 1
        return created
