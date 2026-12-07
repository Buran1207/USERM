"""S&P500 Streamlit workspace: user-defined RRG path filters only.

ETF workspace and all underlying RRG / rotation-rank calculations are untouched.
No automatic pattern discovery, ranking of paths, matrix, replay, or display cap.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .benchmarks import load_spy
from .rrg import RRG_SMA, RRG_LEGACY, METHOD_LABELS
from .signals import window_series
from .stock_rotation import (STOCKS, load_universe, load_stock_bars, load_caps,
                             load_stock_manifest, stock_signals, snapshot, filter_snapshot)
from .trajectory import (QUADRANTS, DEFAULT_PATHS, PATH_OPTIONS, DIRECTIONS,
                         PATH_RULES, trajectory_descriptors, filter_trajectories)
from .trajectory_charts import trajectory_chart, COLORS
from .ui import figstyle
from .config import DATA
from scripts.refresh_data import last_safe_session


@st.cache_data(show_spinner=False)
def prepared(version, method):
    universe = load_universe()
    bars = load_stock_bars()
    caps = load_caps()
    spy = load_spy()
    if spy is None:
        return universe,bars,caps,None,pd.DataFrame()
    signals = stock_signals(bars,universe,spy,method)
    return universe,bars,caps,spy,signals


def _details(signals, selected, asof, calendar, period, matched):
    if not selected:
        st.caption('点击地图彩色末端或在筛选结果表下选择代码，即可查看详细价格与收益。')
        return
    st.subheader('轨迹筛选后的标的详情')
    for ticker in selected[:5]:
        rec = matched.loc[matched.ticker==ticker]
        if rec.empty:
            continue
        r=rec.iloc[0]
        st.markdown(f'**{ticker} · {r.get("name", "")}** · {r.get("sector", "")} · '
                    f'{r.get("path_display", "")} · {r.get("direction", "")}')
        history=window_series(signals,ticker,asof,calendar,period)
        if history.empty:
            continue
        chart=go.Figure()
        chart.add_trace(go.Scatter(x=history.date,y=history.close,name='前复权收盘价',
                                   line=dict(color='#285579',width=2)))
        for n,color in [(20,'#c58a44'),(50,'#8c1d28')]:
            col=f'ma_{n}'
            if col in history:
                chart.add_trace(go.Scatter(x=history.date,y=history[col],name=f'MA{n}',
                                           line=dict(color=color,width=1.2)))
        st.plotly_chart(figstyle(chart,320),use_container_width=True)
        d1,d2,d3=st.columns(3)
        d1.metric(f'{period}日绝对收益',f'{r.ret_window:+.2%}' if pd.notna(r.ret_window) else '—')
        d2.metric(f'{period}日行业超额',f'{r.rel_window:+.2%}' if pd.notna(r.rel_window) else '—')
        d3.metric('行业内排名',f'{int(r.rotation_rank)}' if pd.notna(r.rotation_rank) else '—')


def _table(matched, asof, tail):
    if matched.empty:
        st.info('没有符合全部筛选条件的完整轨迹。未匹配的股票仍以浅灰色尾线显示。')
        return
    names=['ticker','name','sector','path_display','direction','start_quadrant',
           'end_quadrant','dx_window','dy_window','market_cap','cap_asof',
           'ret_window','rel_window','rotation_rank','rs_ratio','rs_momentum']
    shown=matched[[name for name in names if name in matched.columns]].copy()
    shown=shown.rename(columns={
        'ticker':'代码','name':'公司','sector':'GICS行业','path_display':'历史路径',
        'direction':'运动方向','start_quadrant':'尾线起点象限',
        'end_quadrant':'末端象限','dx_window':f'{tail}日ΔX',
        'dy_window':f'{tail}日ΔY','market_cap':'市值（十亿美元）',
        'cap_asof':'市值观察日','ret_window':'观察期绝对收益',
        'rel_window':'观察期行业超额','rotation_rank':'行业内排名',
        'rs_ratio':'RRG X','rs_momentum':'RRG Y'
    })
    if '市值（十亿美元）' in shown:
        shown['市值（十亿美元）']=shown['市值（十亿美元）']/1e9
    for col in [f'{tail}日ΔX',f'{tail}日ΔY','RRG X','RRG Y','市值（十亿美元）']:
        if col in shown:
            shown[col]=shown[col].round(3)
    for col in ('观察期绝对收益','观察期行业超额'):
        if col in shown:
            shown[col]=shown[col].map(lambda value:f'{value:+.2%}' if pd.notna(value) else '—')
    st.dataframe(shown,use_container_width=True,hide_index=True,height=420)
    st.download_button('下载已筛选轨迹 CSV',shown.to_csv(index=False).encode('utf-8-sig'),
        file_name=f'USERM_SP500_FILTERED_PATHS_{asof.date()}.csv',mime='text/csv')


def _selection_from_plot(event, eligible):
    result=[]
    if not event:
        return result
    selection=getattr(event,'selection',None)
    if not selection:
        return result
    points=selection.get('points',[]) if isinstance(selection,dict) else getattr(selection,'points',[])
    for point in points:
        raw=point.get('customdata') if isinstance(point,dict) else None
        if isinstance(raw,(list,tuple)) and raw:
            ticker=str(raw[0])
            if ticker in eligible and ticker not in result:
                result.append(ticker)
    return result


def render():
    st.sidebar.markdown('### S&P500')
    files=sorted(STOCKS.glob('stock_prices_*.csv.gz')) if STOCKS.exists() else []
    required=[STOCKS/'universe.csv',STOCKS/'stock_manifest.json']
    if not files or not all(path.exists() for path in required):
        st.title('S&P500 · RRG 历史轨迹')
        st.info('S&P500历史行情尚未建库。在 GitHub Actions 运行 USERM S&P500 EOD，'
                '首次选择 bootstrap；日常模式为 daily。此页面不会影响 ETF。')
        st.code('data/stocks/universe.csv\ndata/stocks/stock_prices_2020.csv.gz\n'
                'data/stocks/stock_manifest.json',language='text')
        return
    version=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in
                  [*files,*required,STOCKS/'market_caps.csv.gz',DATA/'spy_prices.csv.gz'] if p.exists())
    method=st.sidebar.selectbox('RRG计算方法',[RRG_SMA,RRG_LEGACY],
                                format_func=lambda method:METHOD_LABELS[method])
    with st.spinner('读取S&P500行情并计算既有RRG与行业排名...'):
        universe,bars,caps,spy,signals=prepared(version,method)
    if signals.empty or spy is None:
        st.error('S&P500行情或SPY基准不可用，请检查 stock_manifest.json。')
        return
    calendar=pd.DatetimeIndex(sorted(spy.index.unique()))
    last=min(calendar.max(),signals.date.max())
    research=st.sidebar.date_input('研究日期 / As of',value=last.date(),
              min_value=max(calendar.min().date(),pd.Timestamp('2020-01-02').date()),
              max_value=last.date(),key='sp500_asof')
    asof=calendar[calendar<=pd.Timestamp(research)].max()
    period=st.sidebar.slider('观察周期（交易日）',1,60,20,key='sp500_period',
                   help='只影响收益/行业排名，不改变RRG坐标。')
    tail=st.sidebar.slider('轨迹尾长（历史交易日）',1,40,10,key='sp500_tail',
                   help='例如10表示过去10个交易日加当前日，共11个点；轨迹筛选亦使用这段历史。')
    st.sidebar.divider()
    st.sidebar.markdown('**S&P500 轨迹筛选**')
    paths=st.sidebar.multiselect('历史路径（可多选）',list(PATH_OPTIONS),
                  default=list(DEFAULT_PATHS),key='sp500_paths',
                  help='默认：Improving → Leading 和 Lagging → Improving。清空=不限制路径。')
    path_rule=st.sidebar.radio('历史路径判定口径',list(PATH_RULES),index=0,
                  key='sp500_path_rule',
                  help='实际发生过：尾长内任何相邻交易日穿越即可；起点→末端：只比较首末象限。')
    movements=st.sidebar.multiselect('运动方向（可多选；留空=不限）',list(DIRECTIONS),
                   default=[],key='sp500_movement',
                   help='由可见尾线起点到末端的X/Y净变化决定，不是预测或评分。')
    end_quads=st.sidebar.multiselect('末端象限（可多选；留空=全部）',
                   list(QUADRANTS),default=[],key='sp500_end_quads')
    sectors=st.sidebar.multiselect('GICS行业（留空=全部）',
                   sorted(universe.sector.dropna().unique().tolist()),
                   default=[],key='sp500_sectors')
    mincap=st.sidebar.number_input('最低市值（十亿美元）',min_value=0.,value=0.,step=10.,
                   key='sp500_min_cap')
    has_max=st.sidebar.checkbox('启用市值上限',value=False,key='sp500_cap_upper_enabled')
    maxcap=st.sidebar.number_input('最高市值（十亿美元）',min_value=0.,value=1000.,
                   step=10.,disabled=not has_max,key='sp500_max_cap')
    if has_max and maxcap<mincap:
        st.error('最高市值不能低于最低市值。')
        return
    st.sidebar.divider()
    st.sidebar.markdown('**地图显示**')
    show_context=st.sidebar.checkbox('未匹配轨迹显示浅灰色',value=True,
                   key='sp500_grey_context')
    show_arrows=st.sidebar.checkbox('彩线末端显示方向箭头',value=True,
                   key='sp500_arrows')
    show_labels=st.sidebar.checkbox('显示全部命中股票代码',value=False,
                   key='sp500_labels',help='匹配多时建议关闭，悬停仍能查看代码与日期。')
    meta=load_stock_manifest()
    st.title('S&P500 · RRG 历史轨迹')
    st.caption(f'研究日期 {asof.date()} · SPY统一基准 · {METHOD_LABELS[method]} · '
               f'观察周期{period}日 · 尾长{tail}日 · Yahoo Finance')
    if asof>pd.Timestamp(meta.get('latest_session','1900-01-01')):
        st.warning(f'股票快照最新交易日为{meta.get("latest_session")}，当前研究日可能不完整。')
    try:
        expected=pd.Timestamp(last_safe_session(buffer_minutes=20))
        if last<expected:
            st.warning(f'行情可能滞后：最新 {last.date()}，交易日历预期 {expected.date()}。')
    except Exception:
        pass
    st.caption('历史路径：默认筛选尾长内曾实际发生 Improving → Leading 或 Lagging → Improving。'
               '其他条件以 AND 组合；每个多选控件内部采用 OR。无自动轨迹识别、优先级或数量限制。'
               '灰线为未匹配证券的真实历史尾线，彩线使用与ETF相同的末端象限颜色。')
    snap=snapshot(signals,asof,calendar,period,universe,caps)
    if snap.empty:
        st.warning('所选日期没有有效S&P500结果。')
        return
    active=snap.loc[snap.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    desc=trajectory_descriptors(signals,asof,calendar,tail)
    cap_count=int(snap.market_cap.notna().sum())
    cap_requested=(mincap>0 or has_max)
    cap_available=int(active.market_cap.notna().sum())>0
    if not cap_available:
        st.warning('当前研究日期没有可用Yahoo市值记录（0/503）。'
                   '市值筛选暂时不可用，下面仅按历史路径、方向、象限和行业着色；'
                   '**市值条件没有生效**。待 GitHub 市值更新成功后自动恢复。')
    elif cap_requested and cap_count<len(snap):
        st.info(f'市值仅覆盖 {cap_count}/{len(snap)} 条证券；市值缺失的证券不符合已启用的市值条件，仍为灰线。')
    applied_min_cap=mincap if cap_available else 0
    applied_max_cap=(maxcap if has_max else None) if cap_available else None
    eligible=filter_snapshot(active,applied_min_cap,applied_max_cap,sectors,end_quads)
    eligible=eligible.merge(desc,on='ticker',how='left',validate='one_to_one')
    eligible['complete_tail']=eligible.complete_tail.fillna(False).astype(bool)
    matched_desc=filter_trajectories(eligible,paths,path_rule,movements,end_quads)
    matched=matched_desc.sort_values(['sector','ticker']).copy()
    a,b,c,d=st.columns(4)
    a.metric('有效S&P500轨迹',len(active))
    b.metric('匹配全部条件',len(matched))
    c.metric('浅灰色未匹配',len(active)-len(matched))
    d.metric('市值有记录',f'{cap_count}/{len(snap)}')
    st.caption('市值按有日期的Yahoo快照筛选；历史记录不足时不使用未来市值。'
               '股票历史RRG仍按当前成分名单回看，不能视为历史无偏成分股回测。')
    fig=trajectory_chart(active,signals,asof,calendar,tail,matched.ticker.tolist(),
                         show_context=show_context,show_labels=show_labels,
                         show_arrows=show_arrows,height=700)
    fig.update_layout(clickmode='event+select')
    event=st.plotly_chart(fig,use_container_width=True,on_select='rerun',
                          selection_mode=['points','box','lasso'],key='sp500_path_map')
    selected=_selection_from_plot(event,set(matched.ticker))
    st.caption(f'当前共有 {len(matched)} 条彩色完整轨迹，**不限制彩线数量**；'
               '其余为浅灰色真实轨迹。移动鼠标可查看代码、日期和RRG坐标；'
               '点选彩色末端可展开详情。')
    st.subheader('筛选结果（全部列出，不作自动排序选股）')
    _table(matched,asof,tail)
    options=matched.ticker.tolist()
    additional=st.multiselect('查看筛选结果中的详细走势（最多5只）',options,
                     max_selections=5,key='sp500_detail',
                     help='先根据历史轨迹筛选，再选择标的看价格；此控件不改变地图彩线。')
    chosen=list(dict.fromkeys(selected+additional))[:5]
    _details(signals,chosen,asof,calendar,period,matched)
    with st.expander('筛选规则与数据质量'):
        st.markdown('**历史路径**：按所选尾长内的RRG日线象限序列判断。'
             '“实际发生过”要求相邻完整交易日由A进入B；“起点→末端”只要求首末象限。'
             '“持续A”仅当全窗口未离开A时成立；离开后又回到A标为“返回A”。缺失交易日或坐标的证券不会被彩色选中。')
        st.markdown('**运动方向**：对所选尾线的首末RRG坐标求ΔX、ΔY，严格按符号分类。'
             '这描述相对SPY的运动方向，不代表股票绝对价格方向或买卖建议。')
        st.markdown('**所有条件**：路径、方向、末端象限、GICS行业和市值间是 AND；'
             '每个多选中的选项是 OR；空选项代表不限。不会改变原 RRG、收益或行业内排名。')
        st.markdown('**数据限制**：当前指数成分名单不具有历史PIT完备性；'
             '市值来自Yahoo历史采集快照，未采集的旧日期不会填入未来值。')
        st.json(meta)
