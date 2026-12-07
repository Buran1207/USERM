"""S&P500 V2.2 explicit-filter tests, no network access."""
from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from userm.trajectory import (DEFAULT_PATHS, PATH_OPTIONS, DIRECTIONS, PATH_RULES,
    trajectory_descriptors, filter_trajectories, tail_lines)
from userm.trajectory_charts import (COLORS, BG_COLORS, GREY,
    trajectory_chart, _segments)


def sample(tickers=6):
    calendar=pd.bdate_range('2026-11-02',periods=12)
    # Paths change at known dates; sampled one point per exact market session.
    sequences={
        'IL':['IMPROVING']*7+['LEADING']*5,
        'LI':['LAGGING']*7+['IMPROVING']*5,
        'LL':['LEADING']*12,
        'BACK':['LAGGING']*6+['IMPROVING']*3+['LAGGING']*3,
        'BAD':['LAGGING']*7+['IMPROVING']*5,
        'OTHER':['WEAKENING']*12,
    }
    xy={'IMPROVING':(99.2,100.3),'LEADING':(100.7,100.5),
        'LAGGING':(99.1,99.3),'WEAKENING':(100.4,99.2)}
    result=[]
    for code,quads in sequences.items():
        for i,(d,q) in enumerate(zip(calendar,quads)):
            if code=='BAD' and i==8:continue
            x,y=xy[q]
            # Tiny common movement within quadrant, not enough to cross 100.
            x+=i*.002
            y+=i*.001
            result.append({'ticker':code,'date':d,'rs_ratio':x,
                           'rs_momentum':y,'quadrant':q})
    s=pd.DataFrame(result)
    if tickers>6:
        copies=[]
        for i in range(tickers-6):
            new=s[s.ticker=='IL'].copy()
            new.ticker=f'IL_{i:04d}'
            copies.append(new)
        s=pd.concat([s,*copies],ignore_index=True)
    current=s[s.date==calendar[-1]].copy()
    current['fresh']=True
    current['sector']='Information Technology'
    return s,current,calendar


def test_explicit_defaults_and_path_labels():
    assert DEFAULT_PATHS==('IMPROVING → LEADING','LAGGING → IMPROVING')
    assert all(x in PATH_OPTIONS for x in DEFAULT_PATHS)
    assert set(DIRECTIONS)=={'右上','右下','左上','左下','平行坐标轴或基本静止'}


def test_actual_crossings_not_merely_terminal_quadrant():
    signals,cur,cal=sample()
    d=trajectory_descriptors(signals,cal[-1],cal,tail=6)
    match=filter_trajectories(d,DEFAULT_PATHS)
    assert set(match.ticker)=={'IL','LI','BACK'}
    # BACK crossed LAGGING->IMPROVING, but ended in LAGGING.
    r=d.set_index('ticker').loc['BACK']
    assert 'LAGGING → IMPROVING' in r.events
    assert r.end_quadrant=='LAGGING'
    assert r.window_path=='返回 LAGGING'
    assert '返回 LAGGING' in r.events
    assert 'BACK' not in set(filter_trajectories(d,['持续 LAGGING']).ticker)
    assert 'BACK' in set(filter_trajectories(d,['返回 LAGGING']).ticker)
    assert set(filter_trajectories(d,DEFAULT_PATHS,PATH_RULES[1]).ticker)=={'IL','LI'}
    assert set(filter_trajectories(d,['持续 LEADING']).ticker)=={'LL'}


def test_movement_and_terminal_are_independent_and_precise():
    signals,_,cal=sample()
    d=trajectory_descriptors(signals,cal[-1],cal,tail=6)
    assert d.set_index('ticker').loc['IL','direction']=='右上'
    assert d.set_index('ticker').loc['LI','direction']=='右上'
    matched=filter_trajectories(d,DEFAULT_PATHS,directions=['右上'],
                                 terminal_quadrants=['LEADING'])
    assert matched.ticker.tolist()==['IL']
    assert filter_trajectories(d,DEFAULT_PATHS,directions=['左下']).empty
    # Empty user selections mean no restrictions, not a hidden pre-ranking.
    wide=filter_trajectories(d,paths=(),directions=(),terminal_quadrants=())
    assert set(wide.ticker)=={'IL','LI','LL','BACK','OTHER'}


def test_missing_session_does_not_create_synthetic_transition_or_path():
    signals,_,cal=sample()
    d=trajectory_descriptors(signals,cal[-1],cal,tail=6).set_index('ticker')
    assert bool(d.loc['BAD','complete_tail']) is False
    assert d.loc['BAD','direction']=='历史不完整'
    assert 'BAD' not in set(filter_trajectories(d.reset_index(),DEFAULT_PATHS).ticker)
    tr=tail_lines(signals,['IL','BAD'],cal[-1],6,cal)
    x,y,custom=_segments(tr,['IL','BAD'],cal[-7:])
    assert np.isnan(x).sum()>=3  # separators and true missing market session
    assert any(v==['IL',str(cal[-1].date())] for v in custom)


def test_no_lookahead_in_filters():
    signals,_,cal=sample()
    asof=cal[-3]
    before=trajectory_descriptors(signals,asof,cal,tail=5)
    modified=signals.copy()
    modified.loc[modified.date>asof,'rs_ratio']=5000
    modified.loc[modified.date>asof,'rs_momentum']=0.1
    after=trajectory_descriptors(modified,asof,cal,tail=5)
    pd.testing.assert_frame_equal(before,after)


def test_no_automatic_count_cap_and_exact_etf_palette():
    signals,cur,cal=sample(tickers=156)
    described=trajectory_descriptors(signals,cal[-1],cal,tail=6)
    matched=filter_trajectories(described,DEFAULT_PATHS)
    assert len(matched)==153  # 150 cloned IL + IL + LI + BACK
    assert COLORS=={'LEADING':'#21845f','IMPROVING':'#2767d0',
                    'WEAKENING':'#ca9327','LAGGING':'#df4039'}
    assert GREY=='rgba(97,112,132,0.16)'
    fig=trajectory_chart(cur,signals,cal[-1],cal,6,matched.ticker.tolist(),
                         show_arrows=False)
    # One grey WebGL line trace + one colored WebGL trace for each terminal quadrant.
    assert len(fig.data)==1+2*3  # grey + (lines+endpoints) x 3 terminal quadrants
    assert len(fig.data[0].x)>0  # the unselected remain pale grey
    assert fig.data[0].line.color==GREY
    all_colored_codes=set()
    for trace in fig.data[1:]:
        if trace.mode=='lines':
            all_colored_codes.update(row[0] for row in trace.customdata if row[0])
    assert all_colored_codes==set(matched.ticker)  # not silently truncated to 30/50
    assert len(BG_COLORS)==4
    fig.to_json()


def test_clear_filter_shows_all_complete_no_auto_discovery():
    signals,cur,cal=sample()
    desc=trajectory_descriptors(signals,cal[-1],cal,6)
    all_codes=filter_trajectories(desc,paths=(),directions=(),terminal_quadrants=()).ticker.tolist()
    fig=trajectory_chart(cur,signals,cal[-1],cal,6,all_codes,
                         show_arrows=False,show_labels=True)
    assert all_codes
    assert len([a for a in fig.layout.annotations if a.text in all_codes])==len(all_codes)


def test_python_syntax_and_removed_features():
    root=Path(__file__).resolve().parents[1]
    for path in ('app.py','userm/stock_app.py','userm/trajectory.py','userm/trajectory_charts.py'):
        ast.parse((root/path).read_text(encoding='utf-8'))
    app=(root/'app.py').read_text(encoding='utf-8')
    page=(root/'userm/stock_app.py').read_text(encoding='utf-8')
    chart=(root/'userm/trajectory_charts.py').read_text(encoding='utf-8')
    assert "['ETF', 'S&P500']" in app
    assert 'default=list(DEFAULT_PATHS)' in page
    assert '显示多少条' not in page
    assert '行业轨迹矩阵' not in page
    assert '全市场轨迹回放' not in page
    assert '自动扫描' not in page
    assert 'matrix_chart' not in chart
    assert 'replay_chart' not in chart
