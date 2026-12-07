"""One S&P500 RRG map, with user-filtered colored tails and all others grey.

The map never auto-selects, scores or imposes a number limit. ETF coordinates,
quadrant palette and benchmark are reused without modification.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .trajectory import tail_lines
from .ui import figstyle

# EXACT quadrant palette and tints from the original ETF rotation_map.
COLORS = {'LEADING':'#21845f', 'IMPROVING':'#2767d0',
          'WEAKENING':'#ca9327', 'LAGGING':'#df4039'}
BG_COLORS = {'LEADING':'rgba(69,167,92,0.19)',
             'IMPROVING':'rgba(64,90,213,0.17)',
             'WEAKENING':'rgba(235,188,72,0.18)',
             'LAGGING':'rgba(242,87,89,0.17)'}
GREY = 'rgba(97,112,132,0.16)'  # V2.1 existing unobtrusive background tail


def _span(calendar, asof, tail):
    cal=pd.DatetimeIndex(calendar).sort_values().unique()
    index=cal.get_indexer([pd.Timestamp(asof)])[0]
    return cal[max(0,index-int(tail)):index+1] if index>=0 else cal[:0]


def _segments(trails: pd.DataFrame, tickers, dates):
    """Merge many paths into a single WebGL trace with true per-ticker gaps.

    Four values per point: X, Y, ticker and timestamp for exact tooltip names.
    Missing trading sessions always break paths; never use `connectgaps=True`.
    """
    names=list(dict.fromkeys(tickers))
    if not names or trails.empty or len(dates)==0:
        return [], [], []
    part=trails[trails.ticker.isin(names)].drop_duplicates(['date','ticker'],keep='last')
    if part.empty:
        return [], [], []
    x=part.pivot(index='date',columns='ticker',values='rs_ratio').reindex(index=dates,columns=names)
    y=part.pivot(index='date',columns='ticker',values='rs_momentum').reindex(index=dates,columns=names)
    xx,yy,custom=[],[],[]
    for ticker in names:
        xa=x[ticker].to_numpy(dtype=float)
        ya=y[ticker].to_numpy(dtype=float)
        # A real line needs at least two observations; still keep NaNs between gaps.
        if (np.isfinite(xa) & np.isfinite(ya)).sum()<2:
            continue
        xx.extend(xa.tolist());yy.extend(ya.tolist())
        custom.extend([[ticker,str(d.date())] for d in dates])
        xx.append(np.nan);yy.append(np.nan);custom.append(['',''])
    return xx,yy,custom


def _bounds(active, emphasis):
    x=pd.to_numeric(active.rs_ratio,errors='coerce').replace([np.inf,-np.inf],np.nan).dropna()
    y=pd.to_numeric(active.rs_momentum,errors='coerce').replace([np.inf,-np.inf],np.nan).dropna()
    if x.empty or y.empty:return 98.5,101.5,99.5,100.5
    xmin=min(98.5,float(x.quantile(.01))-.15)
    xmax=max(101.5,float(x.quantile(.99))+.15)
    ymin=min(99.5,float(y.quantile(.01))-.1)
    ymax=max(100.5,float(y.quantile(.99))+.1)
    if not emphasis.empty:
        a=pd.to_numeric(emphasis.rs_ratio,errors='coerce').dropna()
        b=pd.to_numeric(emphasis.rs_momentum,errors='coerce').dropna()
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
        if x1>x0 and y1>y0:
            fig.add_shape(type='rect',x0=x0,x1=x1,y0=y0,y1=y1,
                          fillcolor=BG_COLORS[name],line_width=0,layer='below')
    fig.add_vline(x=100,line_color='#333d48',line_width=1.3)
    fig.add_hline(y=100,line_color='#333d48',line_width=1.3)
    for name,x,y,anchor in [
        ('IMPROVING',xmin+.05,ymax-.04,'left'),
        ('LEADING',xmax-.05,ymax-.04,'right'),
        ('LAGGING',xmin+.05,ymin+.04,'left'),
        ('WEAKENING',xmax-.05,ymin+.04,'right')]:
        fig.add_annotation(x=x,y=y,text=f'<b>{name.title()}</b>',
                           showarrow=False,xanchor=anchor,
                           font=dict(size=13,color=COLORS[name]))


def trajectory_chart(current, signals, asof, calendar, tail, focus,
                     show_context=True, show_labels=False, show_arrows=True,
                     height=680, english=False):
    """Draw EVERY explicitly selected full tail in ETF quadrant colors.

    Unselected securities (including those filtered out by sector/cap/direction)
    remain faint grey context; number of selected paths is never truncated.
    """
    fig=go.Figure()
    active=current.loc[current.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    if active.empty:
        return figstyle(fig,height)
    available=set(active.ticker)
    focus=[ticker for ticker in dict.fromkeys(focus) if ticker in available]
    focus_set=set(focus)
    dates=_span(calendar,asof,tail)
    trails=tail_lines(signals,active.ticker.tolist(),asof,tail,calendar)
    emphasis=trails.loc[trails.ticker.isin(focus_set)]
    bounds=_bounds(active,emphasis)
    _quadrant_background(fig,bounds)
    if show_context:
        context=[ticker for ticker in active.ticker if ticker not in focus_set]
        cx,cy,_=_segments(trails,context,dates)
        if cx:
            fig.add_trace(go.Scattergl(
                x=cx,y=cy,mode='lines',connectgaps=False,
                line=dict(color=GREY,width=.85),
                hoverinfo='skip',name=(f'Unmatched trails ({len(context)})' if english else f'其他轨迹（{len(context)}）'),showlegend=False))
    selected=active.loc[active.ticker.isin(focus_set)].copy()
    for quad in ('LEADING','IMPROVING','WEAKENING','LAGGING'):
        names=selected.loc[selected.quadrant==quad,'ticker'].tolist()
        sx,sy,custom=_segments(emphasis,names,dates)
        if not sx:continue
        fig.add_trace(go.Scattergl(
            x=sx,y=sy,customdata=custom,mode='lines',connectgaps=False,
            line=dict(color=COLORS[quad],width=2.5),name=quad,showlegend=False,
            hovertemplate='<b>%{customdata[0]}</b><br>%{customdata[1]}'
                          '<br>X %{x:.3f} · Y %{y:.3f}<extra></extra>'))
        now=selected[selected.quadrant==quad]
        fig.add_trace(go.Scattergl(
            x=now.rs_ratio,y=now.rs_momentum,mode='markers',
            customdata=[[ticker,str(pd.Timestamp(asof).date())] for ticker in now.ticker],
            marker=dict(color=COLORS[quad],size=9,line=dict(color='white',width=1)),
            name=f'{quad} endpoints' if english else f'{quad}末端',showlegend=False,
            hovertemplate=('<b>%{customdata[0]}</b><br>End %{customdata[1]}' if english
                           else '<b>%{customdata[0]}</b><br>末端 %{customdata[1]}')
                          + '<br>X %{x:.3f} · Y %{y:.3f}<extra></extra>'))
    if show_arrows:
        for ticker in focus:
            g=emphasis.loc[emphasis.ticker==ticker].drop_duplicates('date').set_index('date').reindex(dates)
            if len(g)<2 or not g[['rs_ratio','rs_momentum']].iloc[-2:].notna().all().all():
                continue
            a,b=g.iloc[-2],g.iloc[-1]
            if math.hypot(b.rs_ratio-a.rs_ratio,b.rs_momentum-a.rs_momentum)<1e-9:
                continue
            quad=selected.loc[selected.ticker==ticker,'quadrant'].iloc[0]
            fig.add_annotation(x=float(b.rs_ratio),y=float(b.rs_momentum),
                ax=float(a.rs_ratio),ay=float(a.rs_momentum),axref='x',ayref='y',
                text='',showarrow=True,arrowhead=2,arrowsize=.8,arrowwidth=1.5,
                arrowcolor=COLORS[quad])
    if show_labels:
        for row in selected.itertuples():
            fig.add_annotation(x=float(row.rs_ratio),y=float(row.rs_momentum),
                text=row.ticker,xshift=8,yshift=9,showarrow=False,
                font=dict(color=COLORS[row.quadrant],size=10))
    fig.update_xaxes(range=list(bounds[:2]),title='RRG-style RS-Ratio (100 = neutral)')
    fig.update_yaxes(range=list(bounds[2:]),title='RRG-style RS-Momentum (100 = neutral)')
    fig.update_layout(showlegend=False,dragmode='zoom',
          uirevision=f'sp500-path-{asof}-{tail}',
          title=('S&P500 · Historical RRG trajectories (matched = colored, others = grey)'
                 if english else 'S&P500 · 历史轨迹筛选（彩线=筛选命中，灰线=其余）'))
    return figstyle(fig,height)
