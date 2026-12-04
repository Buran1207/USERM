"""SP500 stock research adapter. ETF computation modules are intentionally untouched.

Use the same peer-relative mechanics from `userm.signals` and the exact existing
SPY-relative RRG approximation from `userm.rrg`. No prospective backtesting claims.
"""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pandas as pd
from .config import DATA, CONFIG
from .rrg import rrg_series, RRG_SMA
from .signals import _one_etf, latest_table

STOCKS = DATA / 'stocks'
FIELDS = ['date','ticker','open','high','low','close','volume']
UNIVERSE_FIELDS = ['ticker','yahoo_ticker','name','sector','subindustry','date_added']


def load_universe(folder: Path = STOCKS):
    f = folder / 'universe.csv'
    if not f.exists():
        return pd.DataFrame(columns=UNIVERSE_FIELDS)
    d = pd.read_csv(f, dtype={'ticker':str,'yahoo_ticker':str,'name':str,'sector':str})
    for c in UNIVERSE_FIELDS:
        if c not in d: d[c] = ''
    return d[UNIVERSE_FIELDS].drop_duplicates('ticker')


def load_stock_bars(folder: Path = STOCKS, start=None, end=None):
    shards = sorted(folder.glob('stock_prices_*.csv.gz'))
    if not shards: return pd.DataFrame(columns=FIELDS)
    if start is not None: shards = [p for p in shards if int(p.stem.split('_')[-1].split('.')[0])>=pd.Timestamp(start).year]
    if end is not None: shards = [p for p in shards if int(p.stem.split('_')[-1].split('.')[0])<=pd.Timestamp(end).year]
    if not shards: return pd.DataFrame(columns=FIELDS)
    d = pd.concat((pd.read_csv(p, dtype={'ticker':str}) for p in shards),ignore_index=True)
    for col in FIELDS:
        if col not in d: raise ValueError(f'Stock shard missing {col}')
    d['date'] = pd.to_datetime(d.date, errors='coerce')
    for c in FIELDS[2:]: d[c]=pd.to_numeric(d[c],errors='coerce')
    d=d.dropna(subset=['date','ticker','close'])
    d=d[d.close>0]
    if start is not None: d=d[d.date>=pd.Timestamp(start)]
    if end is not None: d=d[d.date<=pd.Timestamp(end)]
    return d.sort_values(['ticker','date']).drop_duplicates(['ticker','date'],keep='last').reset_index(drop=True)


def load_caps(folder: Path = STOCKS):
    p = folder/'market_caps.csv.gz'
    if not p.exists(): return pd.DataFrame(columns=['date','ticker','market_cap','retrieved_utc'])
    d=pd.read_csv(p,dtype={'ticker':str,'date':str})
    d['date']=pd.to_datetime(d.date)
    d['market_cap']=pd.to_numeric(d.market_cap,errors='coerce')
    return d


def asof_caps(caps: pd.DataFrame, research_date):
    """Last OBSERVED Yahoo market cap at or before research date; never future values."""
    if caps.empty: return pd.DataFrame(columns=['ticker','market_cap','cap_asof'])
    valid=caps[(caps.date<=pd.Timestamp(research_date)) & (caps.market_cap>0)]
    if valid.empty: return pd.DataFrame(columns=['ticker','market_cap','cap_asof'])
    valid=valid.sort_values(['ticker','date']).drop_duplicates('ticker',keep='last')
    return valid[['ticker','market_cap','date']].rename(columns={'date':'cap_asof'})


def load_stock_manifest(folder: Path = STOCKS):
    f=folder/'stock_manifest.json'
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else {}


def stock_signals(bars: pd.DataFrame, universe: pd.DataFrame, spy: pd.Series,
                  method=RRG_SMA):
    """Full-scope sector peer index per security, SPY-relative RRG per existing rrg_series.

    `etf` is kept as a private generic identifier to reuse unchanged ETF table
    functions; output `ticker` is the user-facing security identifier.
    """
    if bars.empty or universe.empty or spy is None or spy.empty:
        return pd.DataFrame()
    q=bars.merge(universe[['ticker','name','sector']],on='ticker',how='inner',validate='many_to_one')
    if q.empty: return pd.DataFrame()
    q['date']=pd.to_datetime(q.date)
    spy=spy.copy().sort_index()
    spy.index=pd.to_datetime(spy.index).tz_localize(None)
    dates=pd.DatetimeIndex(spy.index.unique()).sort_values()
    outcomes=[]
    for sector, group in q.groupby('sector',sort=True):
        close=group.pivot_table(index='date',columns='ticker',values='close',aggfunc='last').reindex(dates)
        changes=close.pct_change(fill_method=None)
        sums=changes.fillna(0).sum(axis=1)
        counts=changes.notna().sum(axis=1)
        for ticker, sub in group.groupby('ticker',sort=True):
            r=changes[ticker]
            n=counts-r.notna().astype(int)
            peers=(sums-r.fillna(0))/n.replace(0,np.nan)
            peers=peers.where(n>=CONFIG.min_peer_returns)
            peer_index=100*(1+peers.fillna(0)).cumprod()
            peer_index=peer_index.where(peers.notna())
            s=sub.sort_values('date').drop_duplicates('date',keep='last').set_index('date').reindex(dates)
            indicators=_one_etf(s[['open','high','low','close','volume']],peer_index,CONFIG)
            rr=rrg_series(s['close'],spy,method)
            indicators[['rs_ratio','rs_momentum','quadrant']]=rr[['rs_ratio','rs_momentum','quadrant']]
            indicators['raw_relative']=rr['raw_relative']
            indicators['etf']=ticker
            indicators['ticker']=ticker
            indicators['group']=sector
            indicators['name_zh']=sub['name'].iloc[0]
            indicators['peer_count']=n
            # Keep nontrading / missing bar as missing, NOT fresh.
            indicators=indicators.loc[indicators.close.notna()]
            cols=['close','volume','ma_20','ma_50','rvol_20','benchmark_close','rs_ratio','rs_momentum',
                  'quadrant','raw_relative','etf','ticker','group','name_zh','peer_count']
            outcomes.append(indicators[cols].reset_index().rename(columns={'index':'date'}))
    return pd.concat(outcomes,ignore_index=True) if outcomes else pd.DataFrame()


def snapshot(signals, asof, calendar, observation_days, universe, caps):
    if signals.empty: return pd.DataFrame()
    full=latest_table(signals,asof,calendar,observation_days=observation_days)
    full['ticker']=full['etf']
    full=full.merge(universe[['ticker','name','sector','subindustry']],on='ticker',how='left',validate='one_to_one')
    full=full.merge(asof_caps(caps,asof),on='ticker',how='left',validate='one_to_one')
    return full


def filter_snapshot(snap, minimum_bn=0, maximum_bn=None, sectors=None, quadrants=None):
    """Filters never alter source RRG or ranks; missing cap stays visible only with no cap bound."""
    if snap.empty:return snap.copy()
    d=snap.copy()
    if float(minimum_bn)>0: d=d[d.market_cap>=float(minimum_bn)*1e9]
    if maximum_bn is not None: d=d[d.market_cap<=float(maximum_bn)*1e9]
    if sectors: d=d[d.sector.isin(sectors)]
    if quadrants: d=d[d.quadrant.isin(quadrants)]
    return d
