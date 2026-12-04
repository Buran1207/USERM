"""Trajectory-first discovery for USERM S&P500.

All metrics are descriptive transforms of existing SPY-relative RRG coordinates;
no change to RRG, signals, ranking, or tradable universe. No future data.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

PATTERN_ORDER = (
    '进入领先', '弱转强启动', '领先强化', '改善推进', '领先转弱', '弱势延续', '其他轨迹',
)
POSITIVE_PATTERNS = ('进入领先', '弱转强启动', '领先强化', '改善推进')
PATTERN_EXPLANATIONS = {
    '进入领先': '5个交易日前X<100；今天X≥100且Y≥100',
    '弱转强启动': '5个交易日前处于Lagging；今天进入Improving',
    '领先强化': '今天处于Leading，且5日ΔX>0、ΔY>0',
    '改善推进': '今天处于Improving，且5日ΔX>0',
    '领先转弱': '5个交易日前处于Leading；今天进入Weakening',
    '弱势延续': '今天处于Lagging，且5日ΔX<0、ΔY<0',
    '其他轨迹': '不符合上述轨迹形态',
}


def trajectory_metrics(signals: pd.DataFrame, asof, calendar, lookback: int = 5) -> pd.DataFrame:
    """Vectorised as-of trajectory descriptors on exact SPY market sessions.

    A gap in a security's 6 required sessions yields no eligible pattern. This
    avoids accidentally treating 5 available quotes as 5 market sessions.
    """
    cols = ['ticker', 'trajectory_type', 'dx5', 'dy5', 'up_right_days',
            'up_right_ratio', 'start_quadrant', 'end_quadrant', 'pattern_priority']
    cal = pd.DatetimeIndex(calendar).tz_localize(None).normalize().sort_values().unique()
    asof = pd.Timestamp(asof).tz_localize(None).normalize()
    where = cal.get_indexer([asof])[0]
    if where < lookback or signals.empty:
        return pd.DataFrame(columns=cols)
    dates = cal[where-lookback:where+1]
    d = signals.loc[signals.date.isin(dates),
                    ['date', 'ticker', 'rs_ratio', 'rs_momentum', 'quadrant']].copy()
    if d.empty:
        return pd.DataFrame(columns=cols)
    d = d.drop_duplicates(['date', 'ticker'], keep='last')
    x = d.pivot(index='date', columns='ticker', values='rs_ratio').reindex(dates)
    y = d.pivot(index='date', columns='ticker', values='rs_momentum').reindex(dates)
    quadrant = d.pivot(index='date', columns='ticker', values='quadrant').reindex(dates)
    good = x.notna().all(axis=0) & y.notna().all(axis=0)
    dx = x.iloc[-1]-x.iloc[0]
    dy = y.iloc[-1]-y.iloc[0]
    direction = (x.diff().iloc[1:] > 0) & (y.diff().iloc[1:] > 0)
    up_days = direction.sum(axis=0)
    out = pd.DataFrame({
        'ticker': x.columns,
        'dx5': dx.to_numpy(), 'dy5': dy.to_numpy(),
        'up_right_days': up_days.to_numpy(),
        'start_quadrant': quadrant.iloc[0].to_numpy(),
        'end_quadrant': quadrant.iloc[-1].to_numpy(),
        'eligible': good.to_numpy(),
    })
    out['up_right_ratio'] = out['up_right_days'] / lookback
    out['trajectory_type'] = '其他轨迹'
    oldx = x.iloc[0].to_numpy()
    newx = x.iloc[-1].to_numpy()
    newy = y.iloc[-1].to_numpy()
    elig = out['eligible'].to_numpy()
    # First-match precedence makes classes mutually exclusive and reproducible.
    cases = [
        (oldx < 100) & (newx >= 100) & (newy >= 100),
        (out.start_quadrant.eq('LAGGING') & out.end_quadrant.eq('IMPROVING')).to_numpy(),
        (out.end_quadrant.eq('LEADING') & (dx.to_numpy() > 0) & (dy.to_numpy() > 0)),
        (out.end_quadrant.eq('IMPROVING') & (dx.to_numpy() > 0)),
        (out.start_quadrant.eq('LEADING') & out.end_quadrant.eq('WEAKENING')).to_numpy(),
        (out.end_quadrant.eq('LAGGING') & (dx.to_numpy() < 0) & (dy.to_numpy() < 0)),
    ]
    assigned = np.zeros(len(out), dtype=bool)
    for label, mask in zip(PATTERN_ORDER, cases):
        take = elig & mask & ~assigned
        out.loc[take, 'trajectory_type'] = label
        assigned |= take
    # Insufficient data is NOT a candidate, even if its terminal quadrant exists.
    out.loc[~out.eligible, ['trajectory_type','up_right_days','up_right_ratio']] = [
        '历史不足', np.nan, np.nan]
    out['pattern_priority'] = out.trajectory_type.map({x:i for i,x in enumerate(PATTERN_ORDER)}).fillna(99).astype(int)
    out.loc[~out.eligible, ['dx5','dy5']] = np.nan
    return out[cols]


def prioritized(frame: pd.DataFrame, pattern_selection=None, limit: int = 30) -> pd.DataFrame:
    """Order by disclosed pattern class, # up-right days, then ΔX (not a composite score)."""
    if frame.empty:
        return frame.copy()
    d = frame.copy()
    if pattern_selection is not None:
        d = d[d.trajectory_type.isin(pattern_selection)]
    return d.sort_values(
        ['pattern_priority', 'up_right_days', 'dx5', 'ticker'],
        ascending=[True, False, False, True], na_position='last', kind='mergesort'
    ).head(max(0, int(limit))).copy()


def tail_lines(signals: pd.DataFrame, tickers, end, tail: int, calendar):
    """Past N market sessions + current; split at missing bars, never bridge gaps."""
    end = pd.Timestamp(end)
    dates = pd.DatetimeIndex(calendar).sort_values().unique()
    ix = dates.get_indexer([end])[0]
    if ix < 0:
        return pd.DataFrame(columns=['date','ticker','rs_ratio','rs_momentum'])
    span = dates[max(0, ix-int(tail)):ix+1]
    x = signals.loc[signals.date.isin(span) & signals.ticker.isin(set(tickers)),
                    ['date', 'ticker', 'rs_ratio', 'rs_momentum']].copy()
    return x.sort_values(['ticker','date'])
