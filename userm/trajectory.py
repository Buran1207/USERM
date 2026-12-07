"""Explicit, as-of RRG path and direction filters for USERM S&P500.

No automatic trajectory scoring, prioritisation, candidate-count limits or
investment signal. Only descriptive transforms of already-computed RRG X/Y.
All windows use exact trading sessions and never fill missing RRG observations.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

QUADRANTS = ('IMPROVING', 'LEADING', 'WEAKENING', 'LAGGING')
DEFAULT_PATHS = ('IMPROVING → LEADING', 'LAGGING → IMPROVING')
PATH_OPTIONS = DEFAULT_PATHS + tuple(
    f'{a} → {b}'
    for a in QUADRANTS for b in QUADRANTS
    if a != b and f'{a} → {b}' not in DEFAULT_PATHS
) + tuple(f'持续 {q}' for q in QUADRANTS) + tuple(f'返回 {q}' for q in QUADRANTS)
DIRECTIONS = ('右上', '右下', '左上', '左下', '平行坐标轴或基本静止')
PATH_RULES = ('尾长内实际发生过', '尾长起点→末端')


def _direction(dx, dy, eps=1e-9):
    if not (np.isfinite(dx) and np.isfinite(dy)):
        return '历史不完整'
    if abs(dx) <= eps or abs(dy) <= eps:
        return '平行坐标轴或基本静止'
    if dx > 0:
        return '右上' if dy > 0 else '右下'
    return '左上' if dy > 0 else '左下'


def trajectory_descriptors(signals: pd.DataFrame, asof, calendar, tail: int) -> pd.DataFrame:
    """Describe every stock's path in exactly tail+1 market sessions.

    - `events`: all observed adjacent-session quadrant transitions in order,
      with repeated transitions collapsed only in the *set of selectable events*.
    - `window_path`: quadrant at first and last market session, not a claim
      that it traversed no other quadrant.
    - `complete_tail` is False when any RRG point or market session is absent.
      Such a ticker cannot match the user's path/direction filters.
    """
    cols = ['ticker', 'complete_tail', 'start_quadrant', 'end_quadrant',
            'window_path', 'path_display', 'events', 'direction',
            'dx_window', 'dy_window', 'tail_sessions']
    if signals.empty or int(tail) < 1:
        return pd.DataFrame(columns=cols)
    cal = pd.DatetimeIndex(calendar).tz_localize(None).normalize().sort_values().unique()
    end = pd.Timestamp(asof).tz_localize(None).normalize()
    index = cal.get_indexer([end])[0]
    if index < 0:
        return pd.DataFrame(columns=cols)
    span = cal[max(0, index-int(tail)):index+1]
    d = signals.loc[
        (signals.date.isin(span)),
        ['date', 'ticker', 'rs_ratio', 'rs_momentum', 'quadrant']
    ].copy()
    if d.empty:
        return pd.DataFrame(columns=cols)
    d['date'] = pd.to_datetime(d.date).dt.normalize()
    d = d.drop_duplicates(['ticker','date'], keep='last')
    x = d.pivot(index='date', columns='ticker', values='rs_ratio').reindex(span)
    y = d.pivot(index='date', columns='ticker', values='rs_momentum').reindex(span)
    q = d.pivot(index='date', columns='ticker', values='quadrant').reindex(span)
    ready = ((len(span)==int(tail)+1) & x.notna().all(axis=0) &
             y.notna().all(axis=0) & q.notna().all(axis=0) &
             q.isin(QUADRANTS).all(axis=0))
    result = []
    for ticker in x.columns:
        valid = bool(ready[ticker])
        if not valid:
            result.append(dict(ticker=ticker, complete_tail=False,
                 start_quadrant=None, end_quadrant=None, window_path=None,
                 path_display='历史不完整', events=(), direction='历史不完整',
                 dx_window=np.nan, dy_window=np.nan, tail_sessions=int(tail)))
            continue
        qs = q[ticker].tolist()
        changes = []
        full_path = [qs[0]]
        for older, newer in zip(qs[:-1], qs[1:]):
            if older != newer:
                changes.append(f'{older} → {newer}')
                full_path.append(newer)
        if not changes:
            changes = [f'持续 {qs[0]}']
        elif qs[0] == qs[-1]:
            # Leaving a quadrant and returning is NOT continuous residence.
            changes.append(f'返回 {qs[0]}')
        dx = float(x[ticker].iloc[-1] - x[ticker].iloc[0])
        dy = float(y[ticker].iloc[-1] - y[ticker].iloc[0])
        result.append(dict(ticker=ticker, complete_tail=True,
            start_quadrant=qs[0], end_quadrant=qs[-1],
            window_path=(f'{qs[0]} → {qs[-1]}' if qs[0]!=qs[-1] else
                         f'持续 {qs[0]}' if len(full_path)==1 else f'返回 {qs[0]}'),
            path_display=' → '.join(full_path),
            events=tuple(dict.fromkeys(changes)),
            direction=_direction(dx,dy), dx_window=dx, dy_window=dy,
            tail_sessions=int(tail)))
    return pd.DataFrame(result, columns=cols)


def filter_trajectories(descriptors: pd.DataFrame,
                        paths=DEFAULT_PATHS, path_rule=PATH_RULES[0],
                        directions=(), terminal_quadrants=()) -> pd.DataFrame:
    """Conjunction of independent user-selected filters. Empty selection = all.

    Never ranks, scores or caps how many securities to display. A complete tail
    is mandatory for a coloured trajectory so missing bars are never bridged.
    """
    if descriptors.empty:
        return descriptors.copy()
    if path_rule not in PATH_RULES:
        raise ValueError(f'Unknown path interpretation: {path_rule}')
    out = descriptors.loc[descriptors.complete_tail].copy()
    if paths:
        chosen = set(paths)
        if path_rule == PATH_RULES[0]:
            out = out[out.events.map(lambda ev: bool(chosen.intersection(ev)))]
        else:
            out = out[out.window_path.isin(chosen)]
    if directions:
        out = out[out.direction.isin(directions)]
    if terminal_quadrants:
        out = out[out.end_quadrant.isin(terminal_quadrants)]
    return out.sort_values('ticker').reset_index(drop=True)


def tail_lines(signals: pd.DataFrame, tickers, end, tail: int, calendar):
    """Past N market sessions + current; gaps remain absent / NaN when reindexed."""
    end = pd.Timestamp(end)
    dates = pd.DatetimeIndex(calendar).sort_values().unique()
    ix = dates.get_indexer([end])[0]
    if ix < 0:
        return pd.DataFrame(columns=['date','ticker','rs_ratio','rs_momentum'])
    span = dates[max(0,ix-int(tail)):ix+1]
    d = signals.loc[signals.date.isin(span) & signals.ticker.isin(set(tickers)),
                    ['date','ticker','rs_ratio','rs_momentum']].copy()
    return d.sort_values(['ticker','date'])
