"""Yahoo-only market cap regression tests: no network or additional vendor."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.yahoo_caps import _positive, _shares_asof, _raw_close_asof, fetch_market_cap
from scripts.refresh_stocks import _capture_caps
from userm.stock_rotation import asof_caps, filter_snapshot


class FakeYahoo:
    def __init__(self, fast=None, info=None, valuation=None, shares=None,
                 prices=None, errors=()):
        self.fast_info = fast or {}
        self._info = info or {}
        self._valuation = valuation
        self._shares = shares
        self._prices = prices
        self._errors = set(errors)

    def get_info(self):
        if 'info' in self._errors:
            raise RuntimeError('429 Yahoo rate-limited')
        return self._info

    def get_valuation_measures(self, **kwargs):
        if 'valuation' in self._errors:
            raise RuntimeError('Yahoo blocked valuation timeseries')
        return self._valuation

    def get_shares_full(self, **kwargs):
        if 'shares' in self._errors:
            raise RuntimeError('Yahoo shares unavailable')
        return self._shares

    def history(self, **kwargs):
        if 'prices' in self._errors:
            raise RuntimeError('Yahoo chart unavailable')
        return self._prices


def fetch(fake, date='2026-12-04'):
    return fetch_market_cap('AAPL',date,ticker_factory=lambda y:fake)


def test_positive_validation_rejects_missing_and_bad():
    for x in (None, '', 'NA', 0, -1, np.nan, np.inf):
        assert _positive(x) is None
    assert _positive({'raw':1.21e12})==1.21e12


def test_fast_info_uses_existing_yahoo_first():
    c,mode=fetch(FakeYahoo(fast={'market_cap':2.31e12}))
    assert c==2.31e12
    assert mode=='yahoo_fast_info'


def test_info_fallback_stays_with_yahoo():
    c,mode=fetch(FakeYahoo(info={'marketCap':3.02e12}))
    assert c==3.02e12
    assert mode=='yahoo_info'


def test_valuation_timeseries_fallback_stays_with_yahoo():
    table=pd.DataFrame({'Current':[2.6e12]},index=['Market Cap'])
    c,mode=fetch(FakeYahoo(valuation=table))
    assert c==2.6e12
    assert mode=='yahoo_valuation_timeseries'


def test_shares_x_raw_close_not_dividend_adjusted():
    dates=pd.DatetimeIndex(['2026-12-03','2026-12-04','2026-12-07'])
    shares=pd.Series([10e9,11e9,999e9],index=dates)
    prices=pd.DataFrame({'Close':[100.,101.,555.],
                         'Adj Close':[80.,81.,400.]},index=dates)
    c,mode=fetch(FakeYahoo(shares=shares,prices=prices))
    assert c==11e9*101
    assert mode=='yahoo_shares_x_unadjusted_close'
    assert c!=11e9*81
    assert _shares_asof(shares,'2026-12-04')==11e9
    assert _raw_close_asof(FakeYahoo(prices=prices),'2026-12-04')==101


def test_no_made_up_cap_if_yahoo_returns_none():
    cap, reason=fetch(FakeYahoo(errors={'info','valuation','shares'}))
    assert cap is None
    assert 'info=' in reason and 'shares=' in reason


def test_capture_logs_zero_and_still_preserves_prior_without_faking(tmp_path):
    universe=pd.DataFrame({'ticker':['A','B','C'], 'yahoo_ticker':['A','B','C']})
    empty=pd.DataFrame(columns=['date','ticker','market_cap','retrieved_utc'])
    rows,attempts,n=_capture_caps(universe,empty,tmp_path,'2026-12-04',budget=3,
                                   fetcher=lambda t:(None,'Yahoo no market cap'))
    assert n==0 and rows.empty
    assert len(attempts)==3
    assert all(attempts.attempted_date=='2026-12-04')
    valid_rows,_,n=_capture_caps(universe,empty,tmp_path,'2026-12-04',budget=3,
                                  fetcher=lambda t:(1e11,'yahoo_info'))
    assert n==3 and len(valid_rows)==3
    assert set(valid_rows.source_method)=={'yahoo_info'}


def test_zero_coverage_does_not_silently_apply_cap_bound():
    # UI guards against the empty-cap filter; the underlying strict filter
    # remains strictly correct for valid market cap requirements.
    snap=pd.DataFrame({'ticker':['A','B'],'market_cap':[np.nan,np.nan],
                       'sector':['IT','IT'],'quadrant':['LEADING','LEADING']})
    assert filter_snapshot(snap,minimum_bn=100).empty
    # When UI detects 0 valid caps it clearly warns and temporarily disables cap.
    assert set(filter_snapshot(snap,minimum_bn=0).ticker)=={'A','B'}


def test_asof_cap_never_uses_future_snapshot():
    caps=pd.DataFrame({'ticker':['AAPL','AAPL'],
        'date':pd.to_datetime(['2026-12-04','2026-12-07']),
        'market_cap':[1e12,1.2e12], 'source_method':['yahoo_info','yahoo_info']})
    assert asof_caps(caps,'2026-12-03').empty
    assert asof_caps(caps,'2026-12-04').market_cap.iloc[0]==1e12
