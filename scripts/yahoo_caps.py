"""Yahoo-only S&P500 market-cap retrieval with explicit audit and no fabrication.

All paths use yfinance/Yahoo Finance. This is NOT a second data vendor.
Current market capitalization is a snapshot, not historical point-in-time data.
"""
from __future__ import annotations

import math
from typing import Any

import pandas as pd


def _positive(value: Any):
    """Return a positive finite numeric market cap, or None."""
    try:
        if isinstance(value, dict):
            value = value.get('raw', value.get('value'))
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _shares_asof(value, cutoff):
    if value is None:
        return None
    try:
        series = value.iloc[:, 0] if isinstance(value, pd.DataFrame) else value
        series = pd.to_numeric(series, errors='coerce')
        dates = pd.DatetimeIndex(series.index)
        if dates.tz is not None:
            dates = dates.tz_convert('America/New_York').tz_localize(None)
        series = pd.Series(series.to_numpy(), index=dates.normalize())
        series = series.loc[series.index <= pd.Timestamp(cutoff).normalize()].dropna()
        if series.empty:
            return None
        return _positive(series.iloc[-1])
    except (ValueError, TypeError, AttributeError):
        return None


def _raw_close_asof(ticker, cutoff):
    """Unadjusted daily close; adjusted (dividend-adjusted) close is wrong for mcap."""
    target = pd.Timestamp(cutoff).normalize()
    start = (target - pd.Timedelta(days=12)).strftime('%Y-%m-%d')
    end = (target + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    bars = ticker.history(start=start, end=end, interval='1d',
                          auto_adjust=False, repair=False, actions=False,
                          keepna=False, timeout=18)
    if bars is None or bars.empty or 'Close' not in bars:
        return None
    dates = pd.DatetimeIndex(bars.index)
    if dates.tz is not None:
        dates = dates.tz_localize(None)
    raw = pd.Series(pd.to_numeric(bars['Close'], errors='coerce').to_numpy(),
                    index=dates.normalize())
    # Market cap date MUST match the completed session; never use an older bar.
    if target not in raw.index:
        return None
    value = raw.loc[target]
    if isinstance(value, pd.Series):
        value = value.iloc[-1]
    return _positive(value)


def fetch_market_cap(yahoo_ticker: str, cutoff: str, ticker_factory=None):
    """Fetch current Yahoo cap, using Yahoo-only alternatives.

    Returns (USD market cap, method) or (None, reason summary).
    Method order: fast_info -> info -> Yahoo valuation time series ->
                  Yahoo outstanding shares × unadjusted as-of close.
    No shares/quote from another provider, no synthetic market cap.
    """
    if ticker_factory is None:
        import yfinance as yf
        ticker_factory = yf.Ticker
    ticker = ticker_factory(yahoo_ticker)
    issues = []

    try:
        cap = _positive(ticker.fast_info.get('market_cap'))
        if cap is not None:
            return cap, 'yahoo_fast_info'
        issues.append('fast_info=empty')
    except Exception as exc:
        issues.append(f'fast_info={type(exc).__name__}:{str(exc)[:65]}')

    try:
        info = ticker.get_info() or {}
        cap = _positive(info.get('marketCap', info.get('market_cap')))
        if cap is not None:
            return cap, 'yahoo_info'
        issues.append('info=empty')
    except Exception as exc:
        issues.append(f'info={type(exc).__name__}:{str(exc)[:65]}')

    # In yfinance 1.8, this uses Yahoo's fundamentals-timeseries endpoint.
    try:
        valuation = ticker.get_valuation_measures(freq='quarterly', periods=0)
        if isinstance(valuation, pd.DataFrame) and not valuation.empty:
            name = next((k for k in valuation.index
                         if str(k).lower().replace(' ', '').replace('_', '') == 'marketcap'), None)
            if name is not None:
                col = 'Current' if 'Current' in valuation.columns else None
                if col:
                    cap = _positive(valuation.loc[name, col])
                    if cap is not None:
                        return cap, 'yahoo_valuation_timeseries'
        issues.append('valuation=empty')
    except Exception as exc:
        issues.append(f'valuation={type(exc).__name__}:{str(exc)[:65]}')

    try:
        target = pd.Timestamp(cutoff).normalize()
        start = (target - pd.Timedelta(days=730)).strftime('%Y-%m-%d')
        end = (target + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
        shares = _shares_asof(ticker.get_shares_full(start=start, end=end), cutoff)
        if shares is not None:
            close = _raw_close_asof(ticker, cutoff)
            if close is not None:
                cap = _positive(shares * close)
                if cap is not None:
                    return cap, 'yahoo_shares_x_unadjusted_close'
            issues.append('raw_close=missing_target_session')
        else:
            issues.append('shares=empty')
    except Exception as exc:
        issues.append(f'shares={type(exc).__name__}:{str(exc)[:65]}')

    return None, '; '.join(issues)
