from __future__ import annotations
import io
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from userm.rrg import RRG_SMA, rrg_series
from userm.stock_rotation import (stock_signals,snapshot,filter_snapshot,asof_caps,
                                  load_stock_bars,load_universe)
from scripts.refresh_stocks import (parse_constituents,normalize_yahoo,rebase_and_append,
                                    extract_ticker,build_manifest,_capture_caps,persist,
                                    yahoo_symbol)


def test_converted_sp500_quoted_tickers():
    assert yahoo_symbol('BRK.B')=='BRK-B'
    assert yahoo_symbol('bf.b')=='BF-B'


def test_constituents_rejects_bad_source():
    with pytest.raises(ValueError):parse_constituents(pd.DataFrame({'Symbol':['AAPL']}))
    with pytest.raises(ValueError,match='Unexpected'):
        parse_constituents(pd.DataFrame({'Symbol':['AAPL'],'Security':['Apple'],
                                        'GICS Sector':['Information Technology']}))


def test_normalize_no_future_no_fake_prices():
    index=pd.date_range('2026-11-20',periods=4,freq='B')
    raw=pd.DataFrame({'Open':[100,101,102,103], 'High':[99,102,103,104],
        'Low':[99,100,101,102], 'Close':[100,101,102,103], 'Volume':[100,100,100,100]},index=index)
    out=normalize_yahoo(raw,'AAPL','2026-11-24')
    assert list(out)==['date','ticker','open','high','low','close','volume']
    assert out.date.max()=='2026-11-24'
    assert out.loc[0,'high']==100  # bounds reconciled; close untouched
    raw.iloc[1,3]=np.nan
    out=normalize_yahoo(raw,'AAPL','2026-11-24')
    assert '2026-11-23' not in set(out.date) # No fabricated bar


def test_batch_columns_are_resolved():
    date=pd.date_range('2026-11-20',periods=2)
    multi=pd.concat({'BRK-B':pd.DataFrame({'Open':[1,2],'Close':[1,2]},index=date),
                     'AAPL':pd.DataFrame({'Open':[3,4],'Close':[3,4]},index=date)},axis=1)
    assert extract_ticker(multi,'AAPL').Close.iloc[-1]==4
    assert extract_ticker(multi,'ZZZ').empty


def test_adjusted_rebasing_after_dividend():
    old=pd.DataFrame({'date':['2026-11-16','2026-11-17','2026-11-18'],
        'ticker':['AAPL']*3,'open':[99,100,101],'high':[100,101,102],
        'low':[98,99,100],'close':[99,100,101],'volume':[100,100,100]})
    new=old.iloc[1:].copy()
    for c in ('open','high','low','close'):new[c]*=.98
    newer=pd.DataFrame({'date':['2026-11-19'],'ticker':['AAPL'],
        'open':[105.],'high':[106.],'low':[104.],'close':[105.5],'volume':[100.]})
    out=rebase_and_append(old,pd.concat([new,newer],ignore_index=True))
    assert out.close.iloc[0]==pytest.approx(99*.98)
    assert out.close.iloc[1]==pytest.approx(100*.98)
    assert len(out)==4


def test_historical_cap_has_no_lookahead():
    d=pd.DataFrame({'date':pd.to_datetime(['2026-11-24','2026-11-30']),
                    'ticker':['AAPL','AAPL'],'market_cap':[2e12,3e12]})
    assert asof_caps(d,'2026-11-23').empty
    assert asof_caps(d,'2026-11-26').market_cap.iloc[0]==2e12


def _small_dataset():
    idx=pd.bdate_range('2026-01-05',periods=70)
    # SPY adjusted close; sector stock histories have enough peers (>=3).
    spy=pd.Series(np.linspace(100,120,len(idx)),index=idx)
    rows=[];met=[]
    for j,t in enumerate(['AAA','BBB','CCC','DDD','EEE']):
        met.append({'ticker':t,'yahoo_ticker':t,'name':t,'sector':'Information Technology',
                    'subindustry':'Software','date_added':'2024-01-01'})
        for i,date in enumerate(idx):
            x=50+j*5+i*.25+j*i*.005
            rows.append({'date':date,'ticker':t,'open':x,'high':x+1,'low':x-1,
                         'close':x,'volume':100000+i*10})
    return pd.DataFrame(rows),pd.DataFrame(met),spy


def test_stock_rrg_exact_same_as_existing_method_and_rank_unaffected_by_cap_filter():
    bars,master,spy=_small_dataset()
    signals=stock_signals(bars,master,spy,RRG_SMA)
    assert set(signals.ticker)==set(master.ticker)
    assert len(signals)==len(bars)
    a=signals.loc[signals.ticker=='AAA'].sort_values('date').set_index('date')
    r=rrg_series(bars[bars.ticker=='AAA'].set_index('date').close,spy,RRG_SMA)
    assert a.rs_ratio.iloc[-1]==pytest.approx(r.rs_ratio.iloc[-1])
    assert a.rs_momentum.iloc[-1]==pytest.approx(r.rs_momentum.iloc[-1])
    caps=pd.DataFrame({'date':[spy.index[-1]]*5,'ticker':list(master.ticker),
                       'market_cap':[9e11,5e11,1e11,2e10,7e10]})
    snap=snapshot(signals,spy.index[-1],spy.index,20,master,caps)
    filtered=filter_snapshot(snap,minimum_bn=100)
    assert set(filtered.ticker)=={'AAA','BBB','CCC'}
    assert filtered.set_index('ticker').loc['AAA','rotation_rank']==snap.set_index('ticker').loc['AAA','rotation_rank']


def test_save_and_reload_year_shards(tmp_path):
    rows=pd.DataFrame({'date':['2025-12-31','2026-01-02'],'ticker':['AAPL']*2,
        'open':[1.,2.],'high':[2.,3.],'low':[.5,1.5],'close':[1.5,2.5],'volume':[1,1]})
    univ=pd.DataFrame({'ticker':['AAPL'],'yahoo_ticker':['AAPL'],'name':['Apple'],
        'sector':['IT'],'subindustry':['Hardware'],'date_added':['1980-01-01']})
    caps=pd.DataFrame({'date':['2026-01-02'],'ticker':['AAPL'],
                        'market_cap':[3e12],'retrieved_utc':['2026-01-02T10:00:00Z']})
    attempts=pd.DataFrame({'ticker':['AAPL'],'attempted_date':['2026-01-02']})
    manifest=build_manifest(univ,rows,caps,[],'2026-01-02','daily',1)
    persist(tmp_path,univ,rows,caps,attempts,manifest)
    bars=load_stock_bars(tmp_path)
    assert len(bars)==2
    assert len(list(tmp_path.glob('stock_prices_*.csv.gz')))==2
    assert load_universe(tmp_path).ticker.tolist()==['AAPL']
    assert json.loads((tmp_path/'stock_manifest.json').read_text())['fresh_symbols']==1


def test_market_cap_fair_rotation_and_missing_preserved(tmp_path):
    universe=pd.DataFrame({'ticker':['A','B','C'],'yahoo_ticker':['A','B','C']})
    d,att,n=_capture_caps(universe,pd.DataFrame(columns=['date','ticker','market_cap','retrieved_utc']),
         tmp_path,'2026-11-24',budget=2,fetcher=lambda y:None if y=='A' else 1e11)
    assert n==1
    assert set(att.ticker)=={'A','B'}
    att.to_csv(tmp_path/'market_cap_attempts.csv',index=False)
    d2,att2,n2=_capture_caps(universe,d,tmp_path,'2026-11-25',budget=2,
                             fetcher=lambda y:2e11)
    assert 'C' in set(att2.ticker)
    assert n2==2


def test_initial_bootstrap_and_daily_are_independent_of_etf(tmp_path):
    from datetime import datetime,timezone
    from scripts.refresh_stocks import update
    base=pd.DataFrame({
        'Symbol':[f'X{i:03d}' for i in range(500)],
        'Security':[f'Company {i:03d}' for i in range(500)],
        'GICS Sector':[f'Sector {i%11}' for i in range(500)],
        'GICS Sub-Industry':['Test']*500,
    })
    def fake_batch(tickers,start,cutoff):
        dates=pd.bdate_range('2026-11-16',cutoff)
        part={}
        for name in tickers:
            if name=='X499':continue  # one failed quote cannot freeze all stocks
            n=len(dates)
            p=100+np.arange(n)*.3
            part[name]=pd.DataFrame({'Open':p,'High':p+1,'Low':p-1,
                 'Close':p,'Volume':[10000]*n},index=dates)
        return pd.concat(part,axis=1)
    def fake_one(ticker,start,cutoff):
        return pd.DataFrame()
    folder=tmp_path/'stocks'
    meta=update(mode='bootstrap',folder=folder,
        now=datetime(2026,11,20,21,30,tzinfo=timezone.utc),
        universe_getter=lambda:base,batch_fetch=fake_batch,
        single_fetch=fake_one,cap_fetcher=lambda y:1e11,
        cap_budget=500,batch_delay=0)
    assert meta['universe_count']==500
    assert meta['fresh_symbols']==499
    assert 'X499' in meta['stale_or_missing_symbols']
    assert len(load_stock_bars(folder).ticker.unique())==499
    # Next trading session: no quoting beyond the cutoff, no data vendor switching.
    second=update(mode='daily',folder=folder,
        now=datetime(2026,11,23,21,35,tzinfo=timezone.utc),
        universe_getter=lambda:base,batch_fetch=fake_batch,
        single_fetch=fake_one,cap_fetcher=lambda y:1e11,
        cap_budget=125,batch_delay=0)
    assert second['latest_session']=='2026-11-23'
    assert second['fresh_symbols']==499
    assert 'X499' in second['stale_or_missing_symbols']
    assert load_stock_bars(folder).date.max()==pd.Timestamp('2026-11-23')
