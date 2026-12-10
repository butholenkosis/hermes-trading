"""
Run the four existing strategy classes on stored price data and log the results
to strategy_metrics. Used by the signal brief, the RAG answers and the market loop.
"""
from datetime import timedelta
from decimal import Decimal

import numpy as np

from ..ml_models.index_rebalancing import IndexRebalancingStrategy
from ..ml_models.nextday_prediction import NextDayPredictor
from ..ml_models.pivot import PivotStrategy
from ..ml_models.stock_screener import StockScreener
from ..models import PriceBar, StrategyMetrics

_pivot, _predictor, _screener, _index = PivotStrategy(), NextDayPredictor(), StockScreener(), IndexRebalancingStrategy()


def _bars(symbol, n=30, allow_fetch=True):
    """Latest n daily bars, oldest first, as floats. Falls back to yfinance if price_bar is empty."""
    rows = list(PriceBar.objects.filter(symbol=symbol).order_by('-date')[:n])
    if rows or not allow_fetch:
        return [dict(date=r.date, open=float(r.open), high=float(r.high), low=float(r.low),
                     close=float(r.close), volume=int(r.volume)) for r in reversed(rows)]
    try:
        import yfinance as yf
        hist = yf.Ticker(symbol).history(period='3mo', auto_adjust=False).tail(n)
        return [dict(date=idx.date(), open=float(r.Open), high=float(r.High), low=float(r.Low),
                     close=float(r.Close), volume=int(r.Volume)) for idx, r in hist.iterrows()]
    except Exception:
        return []


def _market_cap(symbol):
    try:
        import yfinance as yf
        return float(yf.Ticker(symbol).fast_info['marketCap'])
    except Exception:
        return None


def _add_business_days(d, n):
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def run_all(symbol, signal=None, user=None, effective_date=None, log=True, fetch_market_cap=True,
            allow_fetch=True):
    """
    Evaluate every strategy that has the data it needs. Returns a dict keyed by strategy.
    """
    symbol = symbol.upper()
    bars = _bars(symbol, allow_fetch=allow_fetch)
    out = {'symbol': symbol, 'as_of': bars[-1]['date'].isoformat() if bars else None, 'notes': []}
    if len(bars) < 2:
        out['notes'].append('No price history for this symbol; run load_prices first.')
        return out

    prev, last = bars[-2], bars[-1]
    price = last['close']

    # Pivot levels from the previous session, judged against the latest close
    levels = _pivot.calculate_pivot_points(prev['high'], prev['low'], prev['close'])
    sig, desc = _pivot.generate_signal(levels, price)
    out['pivot'] = {'signal': sig, 'description': desc, 'current_price': round(price, 2),
                    'pivot_points': levels, 'based_on': prev['date'].isoformat()}

    out['next_day'] = _predictor.predict(symbol, last['open'], last['high'], last['low'],
                                         last['close'], last['volume'])

    vols = [b['volume'] for b in bars]
    avg_vol = float(np.mean(vols[-20:]))
    out['volume'] = {'latest': last['volume'], 'avg_20d': int(avg_vol),
                     'ratio': round(last['volume'] / avg_vol, 2) if avg_vol else None}

    mcap = _market_cap(symbol) if fetch_market_cap else None
    if mcap:
        out['screener'] = _screener.screen_for_index_addition(mcap, int(avg_vol), 'Unknown')
    else:
        out['notes'].append('Market cap unavailable, screener skipped.')

    if signal is not None and signal.signal_type in ('index_addition', 'index_removal'):
        announced = signal.created_at.date()
        effective = effective_date or _add_business_days(announced, 5)
        out['index_event'] = _index.analyze_event(
            symbol, 'ADD' if signal.signal_type == 'index_addition' else 'DELETE',
            announced.isoformat(), effective.isoformat(),
            float(signal.current_price or price), signal.index_name or 'SP500')
        if effective_date is None:
            out['notes'].append('Effective date assumed 5 business days after the announcement.')

    if log:
        _log(out, signal, user)
    return out


def _log(out, signal, user):
    rows = []
    sym = out['symbol']
    if 'pivot' in out:
        p = out['pivot']
        rows.append(StrategyMetrics(symbol=sym, strategy='pivot', output_signal=p['signal'],
                                    target_price=Decimal(str(p['pivot_points']['resistance_1'])),
                                    payload=p))
    if 'next_day' in out:
        n = out['next_day']
        rows.append(StrategyMetrics(symbol=sym, strategy='next_day', output_signal=n['prediction'],
                                    confidence=n['confidence'], payload=n))
    if 'screener' in out:
        s = out['screener']
        rows.append(StrategyMetrics(symbol=sym, strategy='screener', output_signal=s['recommendation'],
                                    confidence=s['score'], payload=s))
    if 'index_event' in out and 'error' not in out['index_event']:
        e = out['index_event']
        rows.append(StrategyMetrics(symbol=sym, strategy='index_event', output_signal=e['action'],
                                    target_price=Decimal(str(e['target_price'])) if e['target_price'] else None,
                                    risk_rating=e.get('risk_rating', ''), payload=e))
    for r in rows:
        r.signal, r.user = signal, user
    StrategyMetrics.objects.bulk_create(rows)
