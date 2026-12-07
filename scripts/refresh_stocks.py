"""Single-market-data-source (Yahoo via yfinance) S&P500 updater.

Constituent metadata is obtained from a public Wikipedia-derived CSV on GitHub;
NO stock prices, cap data, or returns are taken from that metadata provider.
This updater does NOT touch existing ETF/SPY files or original algorithms.

Usage:
  python scripts/refresh_stocks.py --mode bootstrap   # once, initial 2020+ build
  python scripts/refresh_stocks.py --mode daily       # scheduled, incremental
"""
from __future__ import annotations
import argparse
import json
import os
import sys
import time
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np
import pandas as pd
import requests

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.refresh_data import last_safe_session
from userm.stock_rotation import STOCKS, FIELDS, load_stock_bars, load_caps, load_universe

CONSTITUENTS_URL=(
    'https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv'
)
PRICE_START='2020-01-01'
BATCH_SIZE=20
BATCH_DELAY=1.1
CAP_LIMIT_DAILY=125
CAP_LIMIT_BOOTSTRAP=550
CAP_ZERO_PROBE=25  # Avoid hammering Yahoo if all fundamental endpoints fail
OUTCOL=FIELDS


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def yahoo_symbol(ticker):
    return str(ticker).strip().upper().replace('.','-')


def parse_constituents(raw: pd.DataFrame):
    needed={'Symbol','Security','GICS Sector'}
    if not needed.issubset(raw.columns):
        raise ValueError(f'Constituent source columns changed; missing {needed-set(raw.columns)}')
    res=pd.DataFrame({
        'ticker':raw['Symbol'].astype(str).str.upper().str.strip(),
        'yahoo_ticker':raw['Symbol'].map(yahoo_symbol),
        'name':raw['Security'].astype(str).str.strip(),
        'sector':raw['GICS Sector'].astype(str).str.strip(),
        'subindustry':raw.get('GICS Sub-Industry',pd.Series('',index=raw.index)).fillna('').astype(str),
        'date_added':raw.get('Date added',pd.Series('',index=raw.index)).fillna('').astype(str),
    })
    res=res[(res.ticker.str.len()>0)&(res.ticker!='NAN')].drop_duplicates('ticker')
    if not 470<=len(res)<=530 or res.sector.nunique()<9:
        raise ValueError(f'Unexpected S&P500 roster size or sectors: {len(res)}, {res.sector.nunique()}')
    return res.sort_values('ticker').reset_index(drop=True)


def refresh_universe(folder=STOCKS, getter=None, max_age_days=7):
    """Fetch weekly, retain approved previous roster on access failure."""
    folder.mkdir(parents=True,exist_ok=True)
    f=folder/'universe.csv'
    meta=folder/'universe_metadata.json'
    if f.exists() and meta.exists():
        try:
            stamp=pd.Timestamp(json.loads(meta.read_text()).get('fetched_utc'))
            if pd.Timestamp.now(tz='UTC')-stamp < pd.Timedelta(days=max_age_days):
                return load_universe(folder),False
        except Exception:pass
    try:
        if getter is None:
            resp=requests.get(CONSTITUENTS_URL,timeout=30,headers={'User-Agent':'USERM-research/2.0'})
            resp.raise_for_status()
            import io
            raw=pd.read_csv(io.StringIO(resp.text))
        else:raw=getter()
        u=parse_constituents(raw)
        u.to_csv(f,index=False,encoding='utf-8')
        meta.write_text(json.dumps({'source':CONSTITUENTS_URL,'fetched_utc':utcnow(),
                  'note':'Wikipedia-derived active roster, not historical PIT membership'},indent=2),encoding='utf-8')
        print(f'[UNIVERSE] updated {len(u)} active securities',flush=True)
        return u,True
    except Exception as exc:
        if f.exists():
            print(f'[WARN] constituent refresh failed, retaining last snapshot: {exc}',flush=True)
            return load_universe(folder),False
        raise RuntimeError('Cannot bootstrap S&P500 universe; source unavailable') from exc


def extract_ticker(batch: pd.DataFrame, symbol: str, single=False):
    if batch is None or batch.empty: return pd.DataFrame()
    if isinstance(batch.columns,pd.MultiIndex):
        for level in (0,1):
            if symbol in batch.columns.get_level_values(level):
                return batch.xs(symbol,axis=1,level=level).copy()
        return pd.DataFrame()
    return batch.copy() if single else pd.DataFrame()


def normalize_yahoo(raw:pd.DataFrame,ticker:str,cutoff:str):
    """Input uses yfinance auto_adjust=True; no extra dividend re-adjustment.

    Keep Yahoo Open/Close/Volume unchanged; reconcile only H/L candle bounds,
    as on existing USERM ETF updater. Never fill missing close or volume.
    """
    if raw is None or raw.empty:return pd.DataFrame(columns=OUTCOL)
    needed=['Open','High','Low','Close','Volume']
    if set(needed)-set(raw):return pd.DataFrame(columns=OUTCOL)
    b=raw[needed].copy()
    idx=pd.DatetimeIndex(b.index)
    b.index=idx.tz_localize(None).normalize()
    b=b.loc[(b.index>=pd.Timestamp(PRICE_START))&(b.index<=pd.Timestamp(cutoff))]
    b=b.sort_index()
    if b.index.has_duplicates:b=b[~b.index.duplicated(keep='last')]
    b=b.apply(pd.to_numeric,errors='coerce')
    valid=np.isfinite(b.to_numpy()).all(axis=1)
    valid=valid&(b[['Open','High','Low','Close']]>0).all(axis=1)&(b.Volume>=0)
    invalid=int((~valid).sum())
    if invalid:print(f'[INVALID BAR] {ticker}: omitted {invalid} bars, no imputation',flush=True)
    b=b.loc[valid].copy()
    if b.empty:return pd.DataFrame(columns=OUTCOL)
    hi=b[['Open','High','Low','Close']].max(axis=1)
    lo=b[['Open','High','Low','Close']].min(axis=1)
    count=((hi>b.High+1e-7)|(lo<b.Low-1e-7)).sum()
    if count:
        print(f'[OHLC-BOUND] {ticker}: reconciled {count} high/low observations; unchanged close',flush=True)
        b['High']=hi;b['Low']=lo
    b=b.rename(columns={x:x.lower() for x in needed})
    b['ticker']=ticker
    b['date']=b.index.strftime('%Y-%m-%d')
    return b[OUTCOL].reset_index(drop=True)


def rebase_and_append(old:pd.DataFrame,new:pd.DataFrame):
    """Re-anchor older adjusted prices if Yahoo restates history after dividends/splits.

    Use first overlap adjusted Close ratio on all dates preceding downloaded tail.
    New tail is authoritative. No second vendor, no synthetic missing bars.
    """
    if new.empty:return old.copy()
    if old.empty:return new.copy().sort_values('date')
    old=old.copy().sort_values('date')
    new=new.sort_values('date').drop_duplicates('date',keep='last')
    overlap=old.merge(new[['date','close']],on='date',how='inner',suffixes=('_old','_new'))
    if overlap.empty:
        # Nonoverlap could be a new IPO or a long suspension: never infer ratios.
        return pd.concat([old,new],ignore_index=True).sort_values('date').drop_duplicates('date',keep='last')
    first=overlap.iloc[0]
    scale=float(first.close_new/first.close_old)
    if not np.isfinite(scale) or not (0.01<scale<100):
        raise ValueError(f'Invalid adjustment scale for {new.ticker.iloc[0]}: {scale}')
    prefix=old.loc[old.date<new.date.min()].copy()
    if abs(scale-1)>1e-5:
        prefix[['open','high','low','close']]*=scale
        print(f'[REBASE] {new.ticker.iloc[0]} historical adjusted prices scaled by {scale:.8g}',flush=True)
    result=pd.concat([prefix,new],ignore_index=True).sort_values('date').drop_duplicates('date',keep='last')
    return result.reset_index(drop=True)


def _download_group(yahoo_tickers,start,cutoff):
    import yfinance as yf
    end=(pd.Timestamp(cutoff)+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    return yf.download(tickers=yahoo_tickers,start=start,end=end,interval='1d',
        group_by='ticker',auto_adjust=True,repair=True,threads=5,
        progress=False,keepna=True,timeout=25)


def _download_one(yahoo_ticker,start,cutoff):
    import yfinance as yf
    end=(pd.Timestamp(cutoff)+pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    return yf.Ticker(yahoo_ticker).history(start=start,end=end,interval='1d',
         auto_adjust=True,repair=True,actions=False,keepna=True,timeout=25)


def price_updates(universe,old,cutoff,mode='daily',batch_fetch=None,single_fetch=None,
                  chunk_size=BATCH_SIZE,batch_delay=BATCH_DELAY):
    batch_fetch=batch_fetch or _download_group
    single_fetch=single_fetch or _download_one
    last_by_ticker=(old.groupby('ticker').date.max().to_dict() if not old.empty else {})
    active=universe[['ticker','yahoo_ticker']].copy()
    # Main 90-calendar-day refresh is enough to detect new distributions/splits;
    # missing tickers are fetched from PRICE_START, not silently skipped.
    too_old=(pd.Timestamp(cutoff)-pd.Timedelta(days=100))
    is_missing=active.ticker.map(lambda x: x not in last_by_ticker or
                         pd.Timestamp(last_by_ticker[x])<too_old)
    old_by_ticker={name:group for name,group in old.groupby('ticker',sort=False)} if not old.empty else {}
    groups=[('recent',active[~is_missing]),('backfill',active[is_missing])]
    results=[];failed=[];success=[]
    for group_kind,items in groups:
        if items.empty:continue
        records=items.to_dict('records')
        start=PRICE_START if group_kind=='backfill' or mode=='bootstrap' else (
            pd.Timestamp(cutoff)-pd.Timedelta(days=120)).strftime('%Y-%m-%d')
        for i in range(0,len(records),chunk_size):
            part=records[i:i+chunk_size]
            ys=[x['yahoo_ticker'] for x in part]
            data=None
            for retry in range(2):
                try:
                    data=batch_fetch(ys,start,cutoff)
                    break
                except Exception as exc:
                    print(f'[BATCH-RETRY] {i//chunk_size} {exc}',flush=True)
                    if retry==0:time.sleep(5)
            for row in part:
                ticker=row['ticker']; yahoo=row['yahoo_ticker']
                raw=extract_ticker(data,yahoo,single=len(ys)==1)
                frame=normalize_yahoo(raw,ticker,cutoff)
                # Recover only the missing security via Yahoo; no backup vendor.
                if frame.empty or frame.date.max()!=cutoff:
                    for retry in range(2):
                        try:
                            frame=normalize_yahoo(single_fetch(yahoo,start,cutoff),ticker,cutoff)
                            if not frame.empty and frame.date.max()==cutoff:break
                        except Exception as exc:
                            print(f'[RETRY] {ticker} {retry+1}: {exc}',flush=True)
                        if retry==0:time.sleep(3)
                old_one=old_by_ticker.get(ticker,pd.DataFrame(columns=OUTCOL))
                if frame.empty:
                    failed.append(ticker)
                    if not old_one.empty:results.append(old_one)
                    print(f'[STALE] {ticker}: Yahoo returned no usable bars',flush=True)
                    continue
                try:
                    merged=rebase_and_append(old_one,frame)
                    results.append(merged)
                    if merged.date.max()==cutoff:success.append(ticker)
                    else:failed.append(ticker)
                    print(f'[PRICE] {ticker}: {len(merged)} bars, latest={merged.date.max()}',flush=True)
                except Exception as exc:
                    failed.append(ticker)
                    if not old_one.empty:results.append(old_one)
                    print(f'[QUALITY-FAIL] {ticker}: {exc}',flush=True)
            if batch_delay:time.sleep(batch_delay)
    active_codes=set(active.ticker)
    historical=old[~old.ticker.isin(active_codes)] if not old.empty else pd.DataFrame(columns=OUTCOL)
    if not historical.empty:results.append(historical)
    if not results:return old.copy(),sorted(set(failed)),sorted(set(success))
    merged=pd.concat(results,ignore_index=True).sort_values(['ticker','date']).drop_duplicates(['ticker','date'],keep='last')
    return merged.reset_index(drop=True),sorted(set(failed)),sorted(set(success))


def _read_attempts(folder):
    f=folder/'market_cap_attempts.csv'
    if not f.exists():return pd.DataFrame(columns=['ticker','attempted_date'])
    return pd.read_csv(f,dtype=str)


def _capture_caps(universe,prior,folder,cutoff,budget=CAP_LIMIT_DAILY,fetcher=None):
    """Independent Yahoo market-cap snapshots, missing values never filled."""
    attempts=_read_attempts(folder)
    at=dict(zip(attempts.ticker,attempts.attempted_date))
    # Sort by least-recent attempt; prevents failed names starving all others.
    roster=universe[['ticker','yahoo_ticker']].copy()
    roster['last_attempt']=roster.ticker.map(at).fillna('1900-01-01')
    roster=roster.sort_values(['last_attempt','ticker']).head(budget)
    rows=[]
    live_yahoo = fetcher is None
    if live_yahoo:
        from scripts.yahoo_caps import fetch_market_cap
        def fetcher(y):
            return fetch_market_cap(y,cutoff)
    attempted=0
    for item in roster.itertuples():
        at[item.ticker]=cutoff
        attempted+=1
        try:
            raw=fetcher(item.yahoo_ticker)
            if isinstance(raw,tuple) and len(raw)==2:
                cap,method=raw
            else:
                cap,method=raw,'user_supplied_fetcher'
            cap=float(cap) if cap is not None else None
            if cap is not None and np.isfinite(cap) and cap>0:
                rows.append({'date':cutoff,'ticker':item.ticker,'market_cap':cap,
                             'retrieved_utc':utcnow(), 'source_method':method})
                print(f'[CAP-OK] {item.ticker}: {cap/1e9:.2f} USD bn via {method}',flush=True)
            else:
                print(f'[CAP-MISSING] {item.ticker}: {str(method)[:250]}',flush=True)
        except Exception as exc:
            print(f'[CAP-ERROR] {item.ticker}: {type(exc).__name__}: {str(exc)[:200]}',flush=True)
        if live_yahoo: time.sleep(0.10)  # Throttle Yahoo metadata requests.
        # No point issuing another 478 requests after a 25-symbol systemic failure.
        # For tests with injected fetchers, always honor the full requested budget.
        if live_yahoo and attempted>=CAP_ZERO_PROBE and not rows:
            print('[CAP-UNAVAILABLE] Yahoo returned no usable capitalization for '
                  f'{attempted} securities. Remaining calls deferred; all cap filters '
                  'remain unavailable until a successful Yahoo snapshot.',flush=True)
            break
    print(f'[CAP-SUMMARY] attempted={attempted} valid_new={len(rows)} '
          f'previous_valid={len(prior)} provider=Yahoo-only',flush=True)
    prior=prior.copy()
    if not prior.empty:prior['date']=pd.to_datetime(prior.date).dt.strftime('%Y-%m-%d')
    updated=(pd.DataFrame(rows) if prior.empty else
             (pd.concat([prior,pd.DataFrame(rows)],ignore_index=True) if rows else prior.copy()))
    if not updated.empty:updated=updated.sort_values(['ticker','date']).drop_duplicates(['ticker','date'],keep='last')
    new_attempts=pd.DataFrame({'ticker':list(at),'attempted_date':list(at.values())})
    return updated,new_attempts,len(rows)


def build_manifest(universe,bars,caps,failed,cutoff,mode,updated_count):
    latest=bars.groupby('ticker').date.max() if not bars.empty else pd.Series(dtype=str)
    caps_current=(caps.sort_values('date').drop_duplicates('ticker',keep='last') if not caps.empty else pd.DataFrame(columns=['ticker']))
    all_codes=universe.ticker.tolist()
    ready=[t for t in all_codes if latest.get(t,'')==cutoff]
    valid_cap_count=len(set(caps_current.ticker) & set(all_codes))
    source_methods=(caps_current['source_method'].fillna('not_recorded').value_counts().to_dict()
                    if 'source_method' in caps_current.columns else {})
    return {'schema':'USERM-SP500-ROTATION-v2','quote_source':'Yahoo Finance via yfinance',
            'composition_source':CONSTITUENTS_URL,'updated_utc':utcnow(),
            'latest_session':cutoff,'mode':mode,'universe_count':len(universe),
            'fresh_symbols':len(ready),'stale_or_missing_symbols':sorted(set(all_codes)-set(ready)),
            'failed_downloads':failed,'active_symbols_with_history':sum(t in latest.index for t in all_codes),
            'price_rows':len(bars),'first_date':bars.date.min() if not bars.empty else None,
            'cap_symbols_with_observations':valid_cap_count,
            'cap_coverage_pct':round(100*valid_cap_count/max(len(all_codes),1),2),
            'cap_source_methods':{str(k):int(v) for k,v in source_methods.items()},
            'cap_status':'available' if valid_cap_count else 'unavailable_yahoo_metadata',
            'cap_queries_returned':updated_count,
            'historical_universe_pit':False,'historical_cap_prior_to_first_snapshot':False,
            'warnings':['Current constituent roster is not point-in-time history.',
                        'Market-cap snapshots are observed, sparse and cannot be backfilled from current values.',
                        'Missing prices remain missing; stale stocks excluded from current RRG and ranks.',
                        'Yahoo Finance data rights must be checked for fund/commercial use or redistribution.']}


def persist(folder,universe,prices,caps,attempts,manifest):
    folder.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='stocks_stage_',dir=folder) as temp:
        stage=Path(temp)
        years=sorted(pd.to_datetime(prices.date).dt.year.unique().tolist()) if not prices.empty else []
        for year in years:
            d=prices.loc[pd.to_datetime(prices.date).dt.year==year,OUTCOL]
            f=stage/f'stock_prices_{year}.csv.gz'
            d.to_csv(f,index=False,compression={'method':'gzip','compresslevel':5,'mtime':0})
            count=len(pd.read_csv(f,usecols=['ticker','date']))
            if count!=len(d):raise RuntimeError(f'Integrity mismatch for {year}')
        if not caps.empty:
            caps.to_csv(stage/'market_caps.csv.gz',index=False,
                        compression={'method':'gzip','compresslevel':5,'mtime':0})
        attempts.to_csv(stage/'market_cap_attempts.csv',index=False)
        universe.to_csv(stage/'universe.csv',index=False)
        (stage/'stock_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        # Replace staged files atomically; github commits all updated artifacts together.
        import os
        for file in stage.iterdir():
            target=folder/file.name
            if target.exists() and target.read_bytes()==file.read_bytes():continue
            os.replace(file,target)


def update(mode='daily',folder=STOCKS,now=None,universe_getter=None,
           batch_fetch=None,single_fetch=None,cap_fetcher=None,
           cap_budget=None,batch_delay=BATCH_DELAY):
    cutoff=last_safe_session(now,buffer_minutes=20)
    folder.mkdir(parents=True,exist_ok=True)
    universe,universe_changed=refresh_universe(folder,universe_getter)
    previous_manifest={}
    old_manifest=folder/'stock_manifest.json'
    if old_manifest.exists():previous_manifest=json.loads(old_manifest.read_text(encoding='utf-8'))
    old=load_stock_bars(folder)
    old['date']=old.date.astype(str) if not old.empty else old.get('date',pd.Series(dtype=str))
    caps=load_caps(folder)
    # A zero-coverage database needs a one-off initial capture, even in daily mode.
    # Returning 0 from fast_info used to be silently accepted forever.
    cap_budget=(cap_budget if cap_budget is not None else
                (CAP_LIMIT_BOOTSTRAP if mode=='bootstrap' or caps.empty else CAP_LIMIT_DAILY))
    if (mode=='daily' and not universe_changed and not old.empty and
        previous_manifest.get('latest_session')==cutoff and
        not previous_manifest.get('stale_or_missing_symbols') and
        int(previous_manifest.get('cap_queries_returned',0))>0):
        print(f'[SKIP] stocks already complete {cutoff}',flush=True)
        return previous_manifest
    print(f'[PLAN] mode={mode} cutoff={cutoff} securities={len(universe)}',flush=True)
    prices,failed,passed=price_updates(universe,old,cutoff,mode=mode,
            batch_fetch=batch_fetch,single_fetch=single_fetch,batch_delay=batch_delay)
    if prices.empty:raise RuntimeError('No stock prices available; no publishing')
    new_caps,attempts,captured=_capture_caps(universe,caps,folder,cutoff,cap_budget,cap_fetcher)
    manifest=build_manifest(universe,prices,new_caps,failed,cutoff,mode,captured)
    if captured==0:
        print('::warning::S&P500 Yahoo market-cap capture returned zero usable '
              'values this run. Price updates may succeed, but the site will '
              'disable market-cap filtering until valid cap records exist.',flush=True)
    persist(folder,universe,prices,new_caps,attempts,manifest)
    print(f'[SUCCESS] {cutoff}: {manifest["fresh_symbols"]}/{len(universe)} stocks fresh; '
          f'cap updates {captured}; missing {len(manifest["stale_or_missing_symbols"])}',flush=True)
    return manifest


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--mode',choices=['bootstrap','daily'],default='daily')
    p.add_argument('--cap-budget',type=int)
    a=p.parse_args()
    if os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('USERM_DATA_AUTHORIZED')!='yes':
        raise SystemExit('Data rights gate: authorize use/redistribution before cloud publishing')
    update(a.mode,cap_budget=a.cap_budget)
