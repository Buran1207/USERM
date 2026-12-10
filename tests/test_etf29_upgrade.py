"""29-ETF expansion checks; all offline, no alternate price vendor."""
from __future__ import annotations
import ast
from pathlib import Path

import numpy as np
import pandas as pd
from userm.data import load_quotes, load_etf_master, table
from userm.signals import calculate_etf_signals
from userm.i18n import etf_name, etf_group
from scripts import refresh_public as p

ROOT = Path(__file__).resolve().parents[1]
NEW = ('IBB','IHI','IHE','IHF','ARKG','ITB','XRT','PEJ','PBJ')


def test_universe_has_29_with_original_groups_unchanged():
    master = load_etf_master()
    maps = table('etf_codes.csv')
    assert master.etf.nunique()==maps.etf.nunique()==len(master)==len(maps)==29
    assert set(master.etf)==set(maps.etf)
    assert set(NEW).issubset(set(master.etf))
    assert master.groupby('group').size().to_dict()=={'行业':11,'科技主题':9,'行业细分':9}
    assert set(master.loc[master.group=='行业细分','etf'])==set(NEW)
    assert all(v.split('.')[0]==k for k,v in maps[['etf','symbol']].itertuples(index=False,name=None))
    assert 'SPY' not in set(master.etf)


def test_untouched_original_etf_peer_results_before_new_download():
    """New metadata alone cannot change peer ranks of original 20 ETFs."""
    master = load_etf_master()
    prices = load_quotes('etfs')
    old_symbols=set(prices.symbol.unique())
    old_master = master[~master.etf.isin(NEW)].copy()
    if len(old_symbols)==29:
        # In a fully upgraded production fixture compare original universe histories.
        old_codes=table('etf_codes.csv')
        old_symbols=set(old_codes.loc[~old_codes.etf.isin(NEW),'symbol'])
        prices=prices[prices.symbol.isin(old_symbols)].copy()
    baseline=calculate_etf_signals(prices,old_master)
    upgraded=calculate_etf_signals(prices,master)
    cols=['etf','date','benchmark_close','rs_ratio','rs_momentum','group']
    baseline=baseline[cols].sort_values(['etf','date']).reset_index(drop=True)
    upgraded=upgraded[cols].sort_values(['etf','date']).reset_index(drop=True)
    pd.testing.assert_frame_equal(baseline,upgraded)


def test_no_auto_selected_limit_or_legacy_formula_reintroduced():
    app=(ROOT/'app.py').read_text(encoding='utf-8')
    assert 'max_selections=max(1, len(symbols))' in app
    assert "'行业细分'" in app
    assert 'rrg_method = RRG_SMA' in app
    assert 'RRG_LEGACY' not in app
    assert "['English', '中文']" in app
    assert etf_group('行业细分', True)=='Industry Subsectors'
    assert etf_name('基因组创新', True)=='Genomic Innovation'


def test_snapshot_guard_and_new_same_session_does_not_skip():
    source=(ROOT/'scripts/refresh_public.py').read_text(encoding='utf-8')
    assert 'old_symbols.issubset(new_symbols)' in source
    assert 'not added' in source
    assert 'published_last_complete_session' in source
    assert "count != 29" in source
    assert "raise RuntimeError(f'{count+1}-way latest-session check failed" in source
    assert "Yahoo Finance via yfinance" in source
    for filename in ('app.py','scripts/refresh_public.py','userm/i18n.py'):
        ast.parse((ROOT/filename).read_text(encoding='utf-8'))
