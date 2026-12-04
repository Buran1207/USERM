"""Dense but readable trajectory-first Plotly RRG maps for USERM S&P500.

Rendering only: all actual coordinates come from the existing RRG implementation.
No new price or scoring formula is introduced.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from .trajectory import POSITIVE_PATTERNS, trajectory_metrics, prioritized, tail_lines
from .ui import figstyle

COLORS = {
    'LEADING': '#208766', 'IMPROVING': '#2b6ecb',
    'WEAKENING': '#c58c34', 'LAGGING': '#cf5557',
}
BG_COLORS = {
    'LEADING': 'rgba(73,165,108,0.085)',
    'IMPROVING': 'rgba(75,126,214,0.085)',
    'WEAKENING': 'rgba(226,174,81,0.075)',
    'LAGGING': 'rgba(218,104,110,0.075)',
}


def _span(calendar, asof, tail):
    cal = pd.DatetimeIndex(calendar).sort_values().unique()
    i = cal.get_indexer([pd.Timestamp(asof)])[0]
    return cal[max(i - int(tail), 0):i+1] if i >= 0 else cal[:0]


def _segments(trails: pd.DataFrame, tickers, dates):
    """Vectorized paths for many tickers; NaNs break gaps and distinct trails."""
    tickers=list(dict.fromkeys(tickers))
    if trails.empty or not len(dates) or not tickers:
        return [], []
    sub=trails.loc[trails.ticker.isin(tickers)].drop_duplicates(['date','ticker'],keep='last')
    if sub.empty:
        return [], []
    x=sub.pivot(index='date',columns='ticker',values='rs_ratio').reindex(index=dates,columns=tickers)
    y=sub.pivot(index='date',columns='ticker',values='rs_momentum').reindex(index=dates,columns=tickers)
    xa=x.to_numpy(dtype=float).T
    ya=y.to_numpy(dtype=float).T
    valid=(np.isfinite(xa)&np.isfinite(ya)).sum(axis=1)>=2
    xa=xa[valid];ya=ya[valid]
    if not len(xa):return [],[]
    # Extra NaN column prevents lines connecting neighboring securities.
    separator=np.full((len(xa),1),np.nan)
    return (np.concatenate([xa,separator],axis=1).ravel().tolist(),
            np.concatenate([ya,separator],axis=1).ravel().tolist())


def _bounds(current, trails=None, include=None):
    x = pd.to_numeric(current.rs_ratio, errors='coerce').replace([np.inf,-np.inf],np.nan).dropna()
    y = pd.to_numeric(current.rs_momentum, errors='coerce').replace([np.inf,-np.inf],np.nan).dropna()
    if x.empty or y.empty:
        return (98.5,101.5,99.25,100.75)
    xmin = min(98.5,float(x.quantile(.01))-.15)
    xmax = max(101.5,float(x.quantile(.99))+.15)
    ymin = min(99.25,float(y.quantile(.01))-.1)
    ymax = max(100.75,float(y.quantile(.99))+.1)
    if include is not None and not include.empty:
        a = pd.to_numeric(include.rs_ratio, errors='coerce').dropna()
        b = pd.to_numeric(include.rs_momentum, errors='coerce').dropna()
        if len(a) and len(b):
            xmin=min(xmin,float(a.min())-.15);xmax=max(xmax,float(a.max())+.15)
            ymin=min(ymin,float(b.min())-.1);ymax=max(ymax,float(b.max())+.1)
    return xmin,xmax,ymin,ymax


def _quadrant_background(fig,bounds):
    xmin,xmax,ymin,ymax=bounds
    for name,(x0,x1,y0,y1) in {
        'IMPROVING':(xmin,100,100,ymax), 'LEADING':(100,xmax,100,ymax),
        'LAGGING':(xmin,100,ymin,100), 'WEAKENING':(100,xmax,ymin,100),
    }.items():
        if x1 > x0 and y1 > y0:
            fig.add_shape(type='rect',x0=x0,x1=x1,y0=y0,y1=y1,
                          fillcolor=BG_COLORS[name],line_width=0,layer='below')
    fig.add_vline(x=100,line_color='#53657b',line_width=1.2)
    fig.add_hline(y=100,line_color='#53657b',line_width=1.2)


def trajectory_chart(current,signals,asof,calendar,tail,focus,show_context=True,height=650):
    """Actual trails are primary, endpoints are secondary; no preselected-stock requirement."""
    fig=go.Figure()
    active=current[current.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    if active.empty:
        return figstyle(fig,height)
    focus=[x for x in dict.fromkeys(focus) if x in set(active.ticker)]
    dates=_span(calendar,asof,tail)
    trails=tail_lines(signals,active.ticker.tolist(),asof,tail,calendar)
    emphasis=trails[trails.ticker.isin(focus)]
    bounds=_bounds(active,include=emphasis)
    _quadrant_background(fig,bounds)
    if show_context:
        bg = [x for x in active.ticker if x not in set(focus)]
        xx,yy=_segments(trails,bg,dates)
        fig.add_trace(go.Scattergl(
            x=xx,y=yy,mode='lines',line=dict(color='rgba(97,112,132,.16)',width=.85),
            hoverinfo='skip',name=f'其他轨迹 ({len(bg)})',showlegend=False,
        ))
    for ticker in focus:
        now=active[active.ticker==ticker].iloc[0]
        color=COLORS.get(now.quadrant,'#667')
        g=emphasis[emphasis.ticker==ticker].drop_duplicates('date').set_index('date').reindex(dates)
        g=g.reset_index().rename(columns={'index':'date'})
        if g[['rs_ratio','rs_momentum']].dropna().empty:
            continue
        valid=g.dropna(subset=['rs_ratio','rs_momentum'])
        a=np.linspace(.25,.95,len(valid))
        # Older nodes translucent; recent ones darker. Missing days remain NaN.
        marker_colors=[f'rgba({int(color[1:3],16)},{int(color[3:5],16)},{int(color[5:7],16)},{k:.3f})' for k in a]
        color_by_date=dict(zip(valid.date,marker_colors))
        fig.add_trace(go.Scatter(
            x=g.rs_ratio,y=g.rs_momentum,mode='lines+markers',name=ticker,
            line=dict(color=color,width=2.8),
            marker=dict(size=[5 if d!=dates[-1] else 10 for d in g.date],
                        color=[color_by_date.get(d,color) for d in g.date],
                        line=dict(width=.35,color='white')),
            customdata=np.column_stack([np.repeat(ticker,len(g)),g.date.dt.strftime('%Y-%m-%d')]),
            hovertemplate='<b>%{customdata[0]}</b><br>%{customdata[1]}<br>X %{x:.3f} · Y %{y:.3f}<extra></extra>',
            connectgaps=False,showlegend=False,
        ))
        # Latest direction arrow only if BOTH most recent market sessions have valid values.
        if len(g)>=2 and g[['rs_ratio','rs_momentum']].iloc[-2:].notna().all().all():
            prev=g.iloc[-2]; end=g.iloc[-1]
            if math.hypot(end.rs_ratio-prev.rs_ratio,end.rs_momentum-prev.rs_momentum)>1e-8:
                fig.add_annotation(x=float(end.rs_ratio),y=float(end.rs_momentum),
                                   ax=float(prev.rs_ratio),ay=float(prev.rs_momentum),
                                   axref='x',ayref='y',text='',showarrow=True,
                                   arrowhead=2,arrowsize=1.1,arrowwidth=2,arrowcolor=color)
    # Label only the first 16 terminals to prevent label saturation.
    for ticker in focus[:16]:
        row=active[active.ticker==ticker]
        if row.empty:continue
        r=row.iloc[0]
        fig.add_annotation(x=float(r.rs_ratio),y=float(r.rs_momentum),
                           text=ticker,showarrow=False,xshift=9,yshift=9,
                           font=dict(size=10,color=COLORS.get(r.quadrant,'#334')))
    fig.update_xaxes(range=list(bounds[:2]),title='SPY-relative RS-Ratio · X = 100 neutral')
    fig.update_yaxes(range=list(bounds[2:]),title='SPY-relative RS-Momentum · Y = 100 neutral')
    fig.update_layout(showlegend=False,dragmode='zoom',uirevision=f'traj-{asof}-{tail}',
                      title='轨迹优先：历史路径 → 运动方向 → 末端象限')
    return figstyle(fig,height)


def matrix_chart(current,signals,asof,calendar,tail,top_per_sector=3):
    """11 independent industry mini-RRGs, each showing trajectories, not a dot cloud."""
    active=current[current.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    sectors=sorted(active.sector.dropna().unique().tolist())
    if not sectors:return figstyle(go.Figure(),440)
    cols=3;rows=math.ceil(len(sectors)/cols)
    titles=[f'{s} · {int((active.sector==s).sum())}' for s in sectors]
    fig=make_subplots(rows=rows,cols=cols,subplot_titles=titles,horizontal_spacing=.055,
                      vertical_spacing=.075)
    trails=tail_lines(signals,active.ticker.tolist(),asof,tail,calendar)
    dates=_span(calendar,asof,tail)
    bounds=_bounds(pd.concat([active[['rs_ratio','rs_momentum']],
                             trails[['rs_ratio','rs_momentum']]],ignore_index=True))
    for k,sector in enumerate(sectors):
        r=k//cols+1;c=k%cols+1
        current_sector=active[active.sector==sector]
        members=current_sector.ticker.tolist()
        sx,sy=_segments(trails,members,dates)
        fig.add_trace(go.Scattergl(x=sx,y=sy,mode='lines',showlegend=False,
                                  line=dict(color='rgba(92,111,131,.24)',width=.85),
                                  hoverinfo='skip'),row=r,col=c)
        selected=prioritized(current_sector,POSITIVE_PATTERNS,top_per_sector)
        for _,candidate in selected.iterrows():
            code=candidate.ticker
            group=trails[trails.ticker==code].drop_duplicates('date').set_index('date').reindex(dates)
            color=COLORS.get(candidate.quadrant,'#536')
            fig.add_trace(go.Scattergl(x=group.rs_ratio,y=group.rs_momentum,
                mode='lines+markers',name=code,showlegend=False,connectgaps=False,
                marker=dict(color=color,size=3),line=dict(color=color,width=2.3),
                hovertemplate=f'{code} X %{{x:.2f}} Y %{{y:.2f}}<extra></extra>'),row=r,col=c)
        fig.add_vline(x=100,line_color='#738093',line_width=1,row=r,col=c)
        fig.add_hline(y=100,line_color='#738093',line_width=1,row=r,col=c)
        fig.update_xaxes(range=list(bounds[:2]),row=r,col=c,showticklabels=True,tickfont=dict(size=8))
        fig.update_yaxes(range=list(bounds[2:]),row=r,col=c,showticklabels=True,tickfont=dict(size=8))
    fig.update_layout(height=max(570,rows*242),showlegend=False,
                      margin=dict(l=20,r=20,t=55,b=25),plot_bgcolor='#f9fbfc',
                      title='行业轨迹矩阵 · 灰线为行业全体，彩线为自动发现的推进轨迹')
    return fig


def replay_chart(current, signals, asof, calendar, days=10, tail=5, focus_limit=20):
    """Animated replay of *all* filtered members' trails, auto-discovering each frame.

    Date-local pattern discovery is recomputed per frame, never from final-date labels.
    Static universe / market-cap filter is explicitly fixed at the selected research date.
    """
    active=current[current.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    codes=active.ticker.tolist()
    if not codes:
        return figstyle(go.Figure(),610)
    cal=pd.DatetimeIndex(calendar).sort_values().unique()
    ix=cal.get_indexer([pd.Timestamp(asof)])[0]
    if ix<0:return figstyle(go.Figure(),610)
    frame_dates=cal[max(0,ix-int(days)):ix+1]
    history_start=cal[max(0,ix-int(days)-max(int(tail),5))]
    history=signals.loc[(signals.date>=history_start)&(signals.date<=pd.Timestamp(asof))&
                        signals.ticker.isin(codes),
                        ['date','ticker','rs_ratio','rs_momentum','quadrant']].copy()
    bounds=_bounds(pd.concat([active[['rs_ratio','rs_momentum']],
                             history[['rs_ratio','rs_momentum']]],ignore_index=True))
    frames=[]
    for dt in frame_dates:
        now=history[history.date==dt].dropna(subset=['rs_ratio','rs_momentum']).copy()
        metrics=trajectory_metrics(history,dt,cal,lookback=5)
        now=now.merge(metrics[['ticker','trajectory_type','pattern_priority','up_right_days','dx5']],
                      on='ticker',how='left')
        focus=prioritized(now,POSITIVE_PATTERNS,focus_limit)
        trails=history[history.date.isin(_span(cal,dt,tail))]
        dates=_span(cal,dt,tail)
        bx,by=_segments(trails,now.ticker.tolist(),dates)
        traces=[go.Scattergl(x=bx,y=by,mode='lines',hoverinfo='skip',
                             line=dict(color='rgba(100,114,130,.20)',width=.9),showlegend=False)]
        for quad in ('LEADING','IMPROVING','WEAKENING','LAGGING'):
            selected=focus.loc[focus.quadrant==quad,'ticker'].tolist()
            sx,sy=_segments(trails,selected,dates)
            traces.append(go.Scattergl(x=sx,y=sy,mode='lines',hoverinfo='skip',
                             line=dict(color=COLORS[quad],width=2.7),showlegend=False))
        hot=set(focus.ticker)
        traces.append(go.Scattergl(
            x=now.rs_ratio,y=now.rs_momentum,mode='markers',showlegend=False,
            text=now.ticker,
            customdata=now[['ticker','trajectory_type']].fillna('—').to_numpy(),
            marker=dict(color=[COLORS.get(q,'#778') if t in hot else 'rgba(117,127,143,.24)'
                               for t,q in zip(now.ticker,now.quadrant)],
                        size=[8 if t in hot else 4 for t in now.ticker]),
            hovertemplate='<b>%{customdata[0]}</b><br>%{customdata[1]}<br>'
                          'X %{x:.3f}, Y %{y:.3f}<extra></extra>'))
        frames.append(go.Frame(name=dt.strftime('%Y-%m-%d'),data=traces))
    fig=go.Figure(data=frames[-1].data,frames=frames)
    _quadrant_background(fig,bounds)
    steps=[dict(label=f.name,method='animate',args=[[f.name],
           {'mode':'immediate','frame':{'duration':0,'redraw':True},
            'transition':{'duration':0}}]) for f in frames]
    fig.update_layout(
        title='全市场轨迹回放 · 彩线为每一日自动识别出的候选轨迹',
        sliders=[dict(active=len(steps)-1,steps=steps,x=.08,len=.9,y=-.13,
                      currentvalue={'prefix':'回放交易日：'})],
        updatemenus=[dict(type='buttons',showactive=False,x=.0,y=-.23,
            buttons=[dict(label='▶ 播放',method='animate',args=[None,
                    {'fromcurrent':False,'frame':{'duration':600,'redraw':True},
                     'transition':{'duration':0}}]),
                     dict(label='Ⅱ 暂停',method='animate',args=[[None],
                    {'mode':'immediate','frame':{'duration':0,'redraw':False},
                     'transition':{'duration':0}}])])],
        margin=dict(l=15,r=15,t=55,b=120),showlegend=False,dragmode='zoom',
        uirevision='trajectory-replay',
    )
    fig.update_xaxes(range=list(bounds[:2]),title='SPY-relative RS-Ratio')
    fig.update_yaxes(range=list(bounds[2:]),title='SPY-relative RS-Momentum')
    fig=figstyle(fig,720)
    # figstyle overwrites the bottom margin; reserve space for play controls.
    fig.update_layout(margin=dict(l=15,r=15,t=55,b=130))
    return fig
