"""USERM S&P500 trajectory-first regression tests (zero live network access)."""
from __future__ import annotations

import ast
from pathlib import Path
import numpy as np
import pandas as pd

from userm.trajectory import (POSITIVE_PATTERNS, PATTERN_ORDER, trajectory_metrics,
                              prioritized, tail_lines)
from userm.trajectory_charts import trajectory_chart, matrix_chart, replay_chart, _segments


def fixture():
    calendar = pd.bdate_range('2026-10-01',periods=14)
    starts = {
        'ENTER':(99.5,100.5,100.3,101.5),
        'START':(99.2,99.4,99.8,100.5),
        'LEAD':(100.2,100.4,101.4,101.4),
        'PUSH':(98.4,100.8,99.5,101.2),
        'TURN':(100.8,100.5,100.4,99.4),
        'WEAK':(99.6,99.4,98.8,98.4),
        'OTHER':(100.7,99.4,100.7,99.5),
        'MISSING':(99.5,100.2,101.1,101.7),
    }
    rows=[]
    for ticker,(x0,y0,x1,y1) in starts.items():
        for i,date in enumerate(calendar):
            if ticker=='MISSING' and i==calendar.size-3:continue
            # lookback starts at day 8; first eight days are held at x0/y0.
            fraction = max(0,(i-8)/5)
            x=x0+(x1-x0)*fraction
            y=y0+(y1-y0)*fraction
            quadrant=('LEADING' if x>=100 and y>=100 else
                'IMPROVING' if x<100 and y>=100 else
                'WEAKENING' if x>=100 and y<100 else 'LAGGING')
            rows.append({'ticker':ticker,'date':date,'rs_ratio':x,
                         'rs_momentum':y,'quadrant':quadrant})
    signals=pd.DataFrame(rows)
    meta=trajectory_metrics(signals,calendar[-1],calendar)
    current=signals[signals.date==calendar[-1]].merge(meta,on='ticker')
    current['fresh']=True
    current['sector']=current.ticker.map({x:'Technology' if i%2 else 'Energy' for i,x in enumerate(starts)})
    return signals,current,calendar


def test_all_trajectory_classes_and_exact_five_trading_days():
    signals,cur,cal=fixture()
    found=cur.set_index('ticker').trajectory_type.to_dict()
    assert found['ENTER']=='进入领先'
    assert found['START']=='弱转强启动'
    assert found['LEAD']=='领先强化'
    assert found['PUSH']=='改善推进'
    assert found['TURN']=='领先转弱'
    assert found['WEAK']=='弱势延续'
    assert found['OTHER']=='其他轨迹'
    assert found['MISSING']=='历史不足'
    assert np.isnan(cur.set_index('ticker').loc['MISSING','dx5'])
    assert cur.set_index('ticker').loc['LEAD','up_right_days']==5


def test_no_forward_lookahead_or_missing_sessions_spliced():
    signals,cur,cal=fixture()
    early=cal[-3]
    before=trajectory_metrics(signals,early,cal).set_index('ticker')
    mutated=signals.copy()
    mutated.loc[mutated.date>early,'rs_ratio']=100000.0
    mutated.loc[mutated.date>early,'rs_momentum']=-100000.0
    after=trajectory_metrics(mutated,early,cal).set_index('ticker')
    pd.testing.assert_frame_equal(before,after)
    subset=tail_lines(signals,['ENTER','MISSING'],cal[-1],5,cal)
    assert len(subset[subset.ticker=='MISSING'])==5  # actual gap preserved, not forward-filled
    x,y=_segments(subset,['ENTER','MISSING'],cal[-6:])
    assert np.isnan(x).sum()>=3  # per-ticker separator and missing day


def test_auto_discovery_is_deterministic_no_new_score():
    _,current,_=fixture()
    ranked=prioritized(current,POSITIVE_PATTERNS,limit=30)
    assert ranked.ticker.tolist()==['ENTER','START','LEAD','PUSH']
    assert not any(x=='MISSING' for x in ranked.ticker)
    assert len(prioritized(current,None,limit=3))==3
    assert set(POSITIVE_PATTERNS).issubset(set(PATTERN_ORDER))


def test_chart_has_trajectories_not_just_endpoints():
    signals,cur,cal=fixture()
    focus=prioritized(cur,POSITIVE_PATTERNS,limit=4).ticker.tolist()
    fig=trajectory_chart(cur,signals,cal[-1],cal,5,focus)
    assert len(fig.data)>=5
    assert any(trace.mode=='lines+markers' for trace in fig.data)
    assert any(trace.mode=='lines' for trace in fig.data)
    assert len(fig.layout.annotations)>0
    fig.to_json()


def test_matrix_shows_industry_paths_and_replay_animates_all_members():
    signals,cur,cal=fixture()
    matrix=matrix_chart(cur,signals,cal[-1],cal,5)
    assert len(matrix.data)>=2
    assert any(t.mode=='lines' for t in matrix.data)
    matrix.to_json()
    replay=replay_chart(cur,signals,cal[-1],cal,days=5,tail=5)
    assert len(replay.frames)==6
    assert len(replay.frames[-1].data)==6
    assert any(np.isfinite(v) for v in replay.frames[-1].data[0].x if v is not None)
    assert all(f.name <= cal[-1].strftime('%Y-%m-%d') for f in replay.frames)
    assert len(replay.layout.updatemenus[0].buttons)==2
    replay.to_json()


def test_streamlit_names_and_python_syntax():
    root=Path(__file__).resolve().parents[1]
    for filename in ('app.py','userm/stock_app.py','userm/trajectory.py',
                     'userm/trajectory_charts.py'):
        ast.parse((root/filename).read_text(encoding='utf-8'))
    app=(root/'app.py').read_text(encoding='utf-8')
    body=(root/'userm/stock_app.py').read_text(encoding='utf-8')
    assert "['ETF', 'S&P500']" in app
    assert "'轨迹机会扫描','行业轨迹矩阵','全市场轨迹回放'" in body
    assert '全市场分布' not in body
    assert '重点高亮' not in body
    assert 'S&P 500 个股' not in body
