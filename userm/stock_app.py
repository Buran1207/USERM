"""Stock rotation UI. Called only when S&P 500 mode is selected in app.py."""
from __future__ import annotations
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
from .benchmarks import load_spy
from .rrg import RRG_SMA, RRG_LEGACY, METHOD_LABELS
from .signals import window_series
from .stock_rotation import (STOCKS, load_universe, load_stock_bars, load_caps,
                             load_stock_manifest, stock_signals, snapshot, filter_snapshot)
from .ui import figstyle, fmt_pct
from .config import DATA
from scripts.refresh_data import last_safe_session

COLORS={'LEADING':'#21845f','IMPROVING':'#2767d0',
        'WEAKENING':'#ca9327','LAGGING':'#df4039'}
QUADRANTS=['LEADING','IMPROVING','WEAKENING','LAGGING']


@st.cache_data(show_spinner=False)
def prepared(version, method):
    universe=load_universe()
    bars=load_stock_bars()
    caps=load_caps()
    spy=load_spy()
    if spy is None:return universe,bars,caps,None,pd.DataFrame()
    signals=stock_signals(bars,universe,spy,method)
    return universe,bars,caps,spy,signals


def map_chart(current: pd.DataFrame, signals: pd.DataFrame, asof,
              focus: list[str], tail: int, draw_all=True):
    fig=go.Figure()
    active=current[current['fresh']].dropna(subset=['rs_ratio','rs_momentum']).copy()
    # Fixed 100-centred quadrants, dynamically framed for legibility.
    colors={'IMPROVING':'rgba(64,90,213,.11)','LEADING':'rgba(69,167,92,.11)',
            'LAGGING':'rgba(242,87,89,.10)','WEAKENING':'rgba(235,188,72,.12)'}
    if active.empty: return figstyle(fig,640)
    # Robust range: central 99% scatter, users can zoom to outliers.
    valsx=active.rs_ratio.replace([np.inf,-np.inf],np.nan).dropna()
    valsy=active.rs_momentum.replace([np.inf,-np.inf],np.nan).dropna()
    xmin=min(98.5,float(valsx.quantile(.005))-.25)
    xmax=max(101.5,float(valsx.quantile(.995))+.25)
    ymin=min(99.25,float(valsy.quantile(.005))-.1)
    ymax=max(100.75,float(valsy.quantile(.995))+.1)
    if focus:
        chosen=active[active.ticker.isin(focus)]
        if not chosen.empty:
            xmin=min(xmin,float(chosen.rs_ratio.min())-.1)
            xmax=max(xmax,float(chosen.rs_ratio.max())+.1)
            ymin=min(ymin,float(chosen.rs_momentum.min())-.1)
            ymax=max(ymax,float(chosen.rs_momentum.max())+.1)
    for q,box in [('IMPROVING',(xmin,100,100,ymax)),('LEADING',(100,xmax,100,ymax)),
                  ('LAGGING',(xmin,100,ymin,100)),('WEAKENING',(100,xmax,ymin,100))]:
        x0,x1,y0,y1=box
        fig.add_shape(type='rect',x0=x0,x1=x1,y0=y0,y1=y1,
                      fillcolor=colors[q],line_width=0,layer='below')
    fig.add_vline(x=100,line_color='#273746',line_width=1.3)
    fig.add_hline(y=100,line_color='#273746',line_width=1.3)
    if draw_all:
        for q in QUADRANTS:
            d=active[(active.quadrant==q) & (~active.ticker.isin(focus))]
            if d.empty:continue
            custom=np.column_stack([
                d.ticker.astype(str).to_numpy(),d.name.fillna('').astype(str).to_numpy(),
                d.sector.fillna('').astype(str).to_numpy(),
                d.market_cap.map(lambda x:f'${x/1e9:,.1f}bn' if pd.notna(x) else 'N/A').to_numpy(),
                d.ret_window.map(fmt_pct).to_numpy(),
                d.rotation_rank.map(lambda x:f'{x:.0f}' if pd.notna(x) else 'N/A').to_numpy(),
            ])
            fig.add_trace(go.Scattergl(
                x=d.rs_ratio,y=d.rs_momentum,mode='markers',name=f'{q} ({len(d)})',
                customdata=custom,marker=dict(size=7,color=COLORS[q],opacity=.53),
                hovertemplate='<b>%{customdata[0]} %{customdata[1]}</b><br>'
                    'Sector %{customdata[2]}<br>Cap %{customdata[3]}<br>'
                    'Window return %{customdata[4]} | Sector rank %{customdata[5]}<br>'
                    'X %{x:.3f} / Y %{y:.3f}<extra></extra>'))
    for ticker in focus[:20]:
        row=active[active.ticker==ticker]
        if row.empty:continue
        rr=row.iloc[0]
        s=signals[(signals.ticker==ticker)&(signals.date<=pd.Timestamp(asof))].tail(tail+1)
        s=s.dropna(subset=['rs_ratio','rs_momentum'])
        if len(s)>1:
            fig.add_trace(go.Scatter(x=s.rs_ratio,y=s.rs_momentum,
                mode='lines+markers',name=f'{ticker} trail',showlegend=False,
                line=dict(color=COLORS.get(rr.quadrant,'#444'),width=2.2),
                marker=dict(size=4),customdata=s.date.dt.strftime('%Y-%m-%d'),
                hovertemplate=f'{ticker} '+'%{customdata}<br>X %{x:.3f}, Y %{y:.3f}<extra></extra>'))
        fig.add_trace(go.Scatter(x=[rr.rs_ratio],y=[rr.rs_momentum],mode='markers+text',
            name=ticker,text=[ticker],textposition='top right',showlegend=False,
            marker=dict(size=14,color=COLORS.get(rr.quadrant,'#555'),line=dict(color='white',width=2)),
            hovertemplate=f'<b>{ticker}</b> X %{{x:.3f}} / Y %{{y:.3f}}<extra></extra>'))
    fig.update_xaxes(range=[xmin,xmax],title='SPY-relative RS-Ratio (100 neutral)')
    fig.update_yaxes(range=[ymin,ymax],title='SPY-relative RS-Momentum (100 neutral)')
    fig.update_layout(uirevision='stock-rrg',dragmode='zoom',legend=dict(orientation='h'))
    return figstyle(fig,670)


def _details(signals, tickers, asof, calendar, period):
    if not tickers:return
    st.subheader('重点股票价格及相对收益')
    for t in tickers[:5]:
        w=window_series(signals,t,asof,calendar,period)
        if w.empty:continue
        fig=go.Figure()
        fig.add_trace(go.Scatter(x=w.date,y=w.close,name=f'{t} adjusted close',line=dict(color='#244a70')))
        for days,color in [(20,'#c58a44'),(50,'#8c1d28')]:
            c=f'ma_{days}'
            if c in w: fig.add_trace(go.Scatter(x=w.date,y=w[c],name=c.upper(),line=dict(color=color)))
        fig.update_layout(title=f'{t} | Adjusted close, MA20/MA50')
        st.plotly_chart(figstyle(fig,340),use_container_width=True)


def render():
    st.sidebar.markdown('### S&P 500 STOCK ROTATION')
    files=sorted(STOCKS.glob('stock_prices_*.csv.gz')) if STOCKS.exists() else []
    required=[STOCKS/'universe.csv',STOCKS/'stock_manifest.json']
    if not files or not all(x.exists() for x in required):
        st.title('S&P 500 个股轮动')
        st.info('尚未建立股票行情库。请先运行 GitHub Actions → USERM S&P500 stock EOD → '
                'Run workflow，选择 bootstrap（首次全量取数）；之后 daily 自动增量更新。'
                '原ETF页面完全不受影响。')
        st.code('data/stocks/universe.csv\ndata/stocks/stock_prices_2020.csv.gz\n'
                'data/stocks/stock_manifest.json',language='text')
        return
    version=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in
                  [*files,*required,STOCKS/'market_caps.csv.gz',DATA/'spy_prices.csv.gz'] if p.exists())
    method=st.sidebar.selectbox('RRG计算方法',[RRG_SMA,RRG_LEGACY],format_func=lambda x:METHOD_LABELS[x])
    with st.spinner('读取标普500行情并计算原有轮动信号...'):
        universe,bars,caps,spy,signals=prepared(version,method)
    if signals.empty or spy is None:
        st.error('股票行情或 SPY 基准不可用；请检查 data/stocks/stock_manifest.json。')
        return
    calendar=pd.DatetimeIndex(sorted(spy.index.unique()))
    last=min(calendar.max(),signals.date.max())
    asof_requested=st.sidebar.date_input('研究日期 / As of',value=last.date(),
                            min_value=max(calendar.min().date(),pd.Timestamp('2020-01-02').date()),
                            max_value=last.date(),key='stock_asof')
    asof=calendar[calendar<=pd.Timestamp(asof_requested)].max()
    period=st.sidebar.slider('观察周期（交易日）',1,60,20,key='stock_period')
    tail=st.sidebar.slider('轨迹尾长（交易日）',1,40,4,key='stock_tail')
    st.sidebar.markdown('#### 股票筛选')
    mincap=st.sidebar.number_input('最低市值（十亿美元 USD bn）',min_value=0.,value=0.,step=10.,key='stock_min_cap')
    has_max=st.sidebar.checkbox('启用市值上限',value=False,key='stock_cap_upper_enabled')
    maxcap=st.sidebar.number_input('最高市值（十亿美元 USD bn）',min_value=0.,value=1000.,step=10.,
                                   disabled=not has_max,key='stock_max_cap')
    all_sectors=sorted(universe.sector.dropna().unique().tolist())
    sectors=st.sidebar.multiselect('GICS行业（不选=全部）',all_sectors,key='stock_sectors')
    quadrants=st.sidebar.multiselect('RRG象限（不选=全部）',QUADRANTS,key='stock_quadrants')
    if has_max and maxcap<mincap:
        st.error('市值上限不得低于下限。')
        return
    st.title('S&P 500 · Stock Rotation')
    meta=load_stock_manifest()
    if asof>pd.Timestamp(meta.get('latest_session','1900-01-01')):
        st.warning(f'股票快照最新交易日为 {meta.get("latest_session")}；研究日尚无完整数据。')
    try:
        expected=pd.Timestamp(last_safe_session(buffer_minutes=20))
        if last<expected: st.warning(f'股票行情快照可能过期：最新可用 {last.date()}，交易日历预期 {expected.date()}。')
    except Exception:pass
    st.caption(f'研究日 {asof.date()} · SPY基准 · {METHOD_LABELS[method]} · 观察{period}交易日 · '
               f'上市证券 {len(universe)} 条 · 数据来源 Yahoo Finance')
    st.info('历史日期采用当前可获得的S&P500成员名单进行回看（不具备严格历史成分股PIT）；'
            '市值只使用研究日期当日或之前已保存的Yahoo快照。此页面用于研究，不能直接作为无偏历史回测。')
    snap=snapshot(signals,asof,calendar,period,universe,caps)
    if snap.empty:
        st.warning('研究日期无股票信号。');return
    if asof<cap_start(caps):
        st.warning('研究日期早于市值快照建立日期；无历史市值可用。市值筛选可能返回空结果，请先取消市值上下限。')
    filtered=filter_snapshot(snap,mincap,maxcap if has_max else None,sectors,quadrants)
    fresh=filtered[filtered.fresh].dropna(subset=['rs_ratio','rs_momentum'])
    counts=st.columns(4)
    counts[0].metric('筛选股票数',len(filtered))
    counts[1].metric('RRG有效 / 最新日',len(fresh))
    counts[2].metric('Leading',int((fresh.quadrant=='LEADING').sum()))
    counts[3].metric('Improving',int((fresh.quadrant=='IMPROVING').sum()))
    total_coverage=int(snap.market_cap.notna().sum())
    st.caption(f'Yahoo市值覆盖 {total_coverage}/{len(snap)}；缺市值不会被默认为0。'
               f'股票行情最新完整度 {meta.get("fresh_symbols", "—")}/{meta.get("universe_count", len(universe))}。')
    tabs=st.tabs(['RRG轮动地图','行业分布与排名','数据质量'])
    with tabs[0]:
        list_codes=sorted(fresh.ticker.unique())
        focus=st.multiselect('高亮并显示轨迹（最多20只）',list_codes,max_selections=20,
                             default=[x for x in st.session_state.get('stock_focus',[]) if x in list_codes],
                             key='stock_focus_selector')
        st.session_state['stock_focus']=focus
        st.caption('全部股票以淡色散点显示；仅高亮股票显示名称、轨迹。可框选或套索选取股票查看下方明细。')
        display_mode=st.radio('地图模式',['全市场分布','重点高亮','个股轨迹'],
                              index=0,horizontal=True,key='stock_map_mode')
        fig=map_chart(fresh,signals,asof,focus if display_mode!='全市场分布' else [],
                      tail,draw_all=display_mode!='个股轨迹')
        ev=st.plotly_chart(fig,use_container_width=True,on_select='rerun',
                           selection_mode=['points','box','lasso'],key='stock_rrg_chart')
        picked=[]
        if ev and ev.selection and ev.selection.points:
            for pt in ev.selection.points:
                d=pt.get('customdata')
                if isinstance(d,(list,tuple)) and d and isinstance(d[0],str):
                    if d[0] in list_codes and d[0] not in picked:picked.append(d[0])
        if picked: st.caption('当前框选：'+', '.join(picked[:30]))
        detail_tickers=list(dict.fromkeys(focus+picked))[:5]
        _details(signals,detail_tickers,asof,calendar,period)
    with tabs[1]:
        c=pd.crosstab(fresh.sector,fresh.quadrant).reindex(columns=QUADRANTS,fill_value=0)
        if not c.empty:
            fig=go.Figure()
            for q in QUADRANTS:
                fig.add_bar(y=c.index,x=c[q],orientation='h',name=q,marker_color=COLORS[q])
            fig.update_layout(barmode='stack',height=max(450,len(c)*35),xaxis_title='股票数量')
            st.plotly_chart(figstyle(fig,max(450,len(c)*35)),use_container_width=True)
        order=['ticker','name','sector','market_cap','cap_asof','rotation_rank',
               'rotation_score','ret_window','rel_window','quadrant','rs_ratio','rs_momentum','rvol_20']
        out=fresh[[x for x in order if x in fresh]].sort_values(['sector','rotation_rank','ticker'])
        st.dataframe(out,use_container_width=True,hide_index=True,height=540)
        st.download_button('下载筛选后的个股结果 CSV',out.to_csv(index=False).encode('utf-8-sig'),
                           file_name=f'USERM_SP500_{asof.date()}.csv',mime='text/csv')
    with tabs[2]:
        st.json(meta)
        st.caption('市值来自Yahoo fast_info；缺失数据不填充。'
                   '当前成分列表来自公开Wikipedia转录数据，不是第二家行情供应商。'
                   '历史研究日期的成分股可能含幸存者偏差。')


def cap_start(caps):
    return caps.date.min() if not caps.empty else pd.Timestamp.max
