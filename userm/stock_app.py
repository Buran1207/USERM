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
from .i18n import (tr, path_label, movement_label, path_rule_label,
                   rrg_method as method_label)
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


def _details(signals, selected, asof, calendar, period, matched, english):
    if not selected:
        st.caption(tr(english, 'Select a colored trail endpoint or choose a ticker below to inspect its price and returns.',
                          '点击地图彩色末端或在筛选结果表下选择代码，即可查看详细价格与收益。'))
        return
    st.subheader(tr(english, 'Selected trajectory details', '轨迹筛选后的标的详情'))
    for ticker in selected[:5]:
        rec = matched.loc[matched.ticker==ticker]
        if rec.empty:
            continue
        r=rec.iloc[0]
        st.markdown(f'**{ticker} · {r.get("name", "")}** · {r.get("sector", "")} · '
                    f'{path_label(r.get("path_display", ""), english)} · {movement_label(r.get("direction", ""), english)}')
        history=window_series(signals,ticker,asof,calendar,period)
        if history.empty:
            continue
        chart=go.Figure()
        chart.add_trace(go.Scatter(x=history.date,y=history.close,name=tr(english, 'Adjusted close', '前复权收盘价'),
                                   line=dict(color='#285579',width=2)))
        for n,color in [(20,'#c58a44'),(50,'#8c1d28')]:
            col=f'ma_{n}'
            if col in history:
                chart.add_trace(go.Scatter(x=history.date,y=history[col],name=f'MA{n}',
                                           line=dict(color=color,width=1.2)))
        st.plotly_chart(figstyle(chart,320),use_container_width=True)
        d1,d2,d3=st.columns(3)
        d1.metric(tr(english, f'{period}D absolute return', f'{period}日绝对收益'),f'{r.ret_window:+.2%}' if pd.notna(r.ret_window) else '—')
        d2.metric(tr(english, f'{period}D sector excess', f'{period}日行业超额'),f'{r.rel_window:+.2%}' if pd.notna(r.rel_window) else '—')
        d3.metric(tr(english, 'Sector rank', '行业内排名'),f'{int(r.rotation_rank)}' if pd.notna(r.rotation_rank) else '—')


def _table(matched, asof, tail, english):
    if matched.empty:
        st.info(tr(english, 'No complete trajectories match every filter. Other trails remain visible in light grey.',
                       '没有符合全部筛选条件的完整轨迹。未匹配的股票仍以浅灰色尾线显示。'))
        return
    names=['ticker','name','sector','path_display','direction','start_quadrant',
           'end_quadrant','dx_window','dy_window','market_cap','cap_asof',
           'ret_window','rel_window','rotation_rank','rs_ratio','rs_momentum']
    shown=matched[[name for name in names if name in matched.columns]].copy()
    if english:
        if 'path_display' in shown:
            shown['path_display'] = shown['path_display'].map(lambda x: path_label(x, english))
        if 'direction' in shown:
            shown['direction'] = shown['direction'].map(lambda x: movement_label(x, english))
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
    if english:
        en_headers = {
          '代码':'Ticker', '公司':'Company', 'GICS行业':'GICS sector',
          '历史路径':'Trajectory path', '运动方向':'Direction',
          '尾线起点象限':'Start quadrant', '末端象限':'End quadrant',
          '市值（十亿美元）':'Market cap (USD bn)', '市值观察日':'Market-cap as of',
          '观察期绝对收益':'Period absolute return', '观察期行业超额':'Period sector excess',
          '行业内排名':'Sector rank',
        }
        en_headers[f'{tail}日ΔX'] = f'{tail}D ΔX'
        en_headers[f'{tail}日ΔY'] = f'{tail}D ΔY'
        shown = shown.rename(columns=en_headers)
    st.dataframe(shown,use_container_width=True,hide_index=True,height=420)
    st.download_button(tr(english, 'Download filtered trajectories CSV', '下载已筛选轨迹 CSV'),shown.to_csv(index=False).encode('utf-8-sig'),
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


def render(english=False):
    st.sidebar.markdown('### S&P500')
    files=sorted(STOCKS.glob('stock_prices_*.csv.gz')) if STOCKS.exists() else []
    required=[STOCKS/'universe.csv',STOCKS/'stock_manifest.json']
    if not files or not all(path.exists() for path in required):
        st.title(tr(english, 'S&P500 · RRG Trajectories', 'S&P500 · RRG 历史轨迹'))
        st.info(tr(english,
            'S&P500 price history is not initialized. Run USERM S&P500 EOD in GitHub Actions: '
            'bootstrap for initial history, daily for later updates. ETF data is unaffected.',
            'S&P500历史行情尚未建库。在 GitHub Actions 运行 USERM S&P500 EOD，'
            '首次选择 bootstrap；日常模式为 daily。此页面不会影响 ETF。'))
        st.code('data/stocks/universe.csv\ndata/stocks/stock_prices_2020.csv.gz\n'
                'data/stocks/stock_manifest.json',language='text')
        return
    version=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in
                  [*files,*required,STOCKS/'market_caps.csv.gz',DATA/'spy_prices.csv.gz'] if p.exists())
    method=st.sidebar.selectbox(tr(english, 'RRG formula', 'RRG计算方法'),[RRG_SMA,RRG_LEGACY],
                                format_func=lambda method:method_label(method, english))
    with st.spinner(tr(english, 'Loading S&P500 EOD data and calculating RRG and sector ranks...',
                       '读取S&P500行情并计算既有RRG与行业排名...')):
        universe,bars,caps,spy,signals=prepared(version,method)
    if signals.empty or spy is None:
        st.error(tr(english, 'S&P500 data or SPY benchmark unavailable; check stock_manifest.json.',
                      'S&P500行情或SPY基准不可用，请检查 stock_manifest.json。'))
        return
    calendar=pd.DatetimeIndex(sorted(spy.index.unique()))
    last=min(calendar.max(),signals.date.max())
    research=st.sidebar.date_input(tr(english, 'As of', '研究日期'),value=last.date(),
              min_value=max(calendar.min().date(),pd.Timestamp('2020-01-02').date()),
              max_value=last.date(),key='sp500_asof')
    asof=calendar[calendar<=pd.Timestamp(research)].max()
    period=st.sidebar.slider(tr(english, 'Observation period (sessions)', '观察周期（交易日）'),
                   1,60,20,key='sp500_period',
                   help=tr(english, 'Affects returns and sector ranks only, not RRG coordinates.',
                           '只影响收益/行业排名，不改变RRG坐标。'))
    tail=st.sidebar.slider(tr(english, 'Trajectory tail (prior sessions)', '轨迹尾长（历史交易日）'),
                   1,40,10,key='sp500_tail',
                   help=tr(english, 'Tail 10 means 10 previous sessions plus the current point; path filters use the same window.',
                           '尾长10表示前10个交易日加当前点，共11个点；路径筛选使用相同窗口。'))
    st.sidebar.divider()
    st.sidebar.markdown(tr(english, '**S&P500 Trajectory Filters**', '**S&P500 轨迹筛选**'))
    paths=st.sidebar.multiselect(tr(english, 'Historical path (multi-select)', '历史路径（可多选）'),
                  list(PATH_OPTIONS), default=list(DEFAULT_PATHS), key='sp500_paths',
                  format_func=lambda value:path_label(value, english),
                  help=tr(english, 'Defaults: Improving → Leading and Lagging → Improving. Clear = any path.',
                          '默认：Improving → Leading 和 Lagging → Improving。清空=不限制路径。'))
    path_rule=st.sidebar.radio(tr(english, 'Path matching rule', '历史路径判定口径'),
                  list(PATH_RULES),index=0,key='sp500_path_rule',
                  format_func=lambda value:path_rule_label(value, english),
                  help=tr(english, 'Actual crossing checks adjacent sessions; start → end compares only tail endpoints.',
                          '实际发生过：尾长内相邻交易日发生穿越；起点→末端：只比较首末象限。'))
    movements=st.sidebar.multiselect(tr(english, 'Direction (blank = any)', '运动方向（留空=不限）'),
                   list(DIRECTIONS),default=[],key='sp500_movement',
                   format_func=lambda value:movement_label(value,english),
                   help=tr(english, 'Derived from the net change in RRG X/Y across the visible tail; not a forecast or score.',
                           '按尾线首末RRG X/Y净变化判断，不是预测或评分。'))
    end_quads=st.sidebar.multiselect(tr(english, 'End quadrant (blank = all)', '末端象限（留空=全部）'),
                   list(QUADRANTS),default=[],key='sp500_end_quads')
    sectors=st.sidebar.multiselect(tr(english, 'GICS sector (blank = all)', 'GICS行业（留空=全部）'),
                   sorted(universe.sector.dropna().unique().tolist()),
                   default=[],key='sp500_sectors')
    mincap=st.sidebar.number_input(tr(english, 'Minimum market cap (USD bn)', '最低市值（十亿美元）'),min_value=0.,value=0.,step=10.,
                   key='sp500_min_cap')
    has_max=st.sidebar.checkbox(tr(english, 'Enable market-cap ceiling', '启用市值上限'),value=False,key='sp500_cap_upper_enabled')
    maxcap=st.sidebar.number_input(tr(english, 'Maximum market cap (USD bn)', '最高市值（十亿美元）'),min_value=0.,value=1000.,
                   step=10.,disabled=not has_max,key='sp500_max_cap')
    if has_max and maxcap<mincap:
        st.error(tr(english, 'Maximum market cap must not be less than minimum.', '最高市值不能低于最低市值。'))
        return
    st.sidebar.divider()
    st.sidebar.markdown(tr(english, '**Map Display**', '**地图显示**'))
    show_context=st.sidebar.checkbox(tr(english, 'Show unmatched trails in light grey', '未匹配轨迹显示浅灰色'),value=True,
                   key='sp500_grey_context')
    show_arrows=st.sidebar.checkbox(tr(english, 'Show arrows at colored endpoints', '彩线末端显示方向箭头'),value=True,
                   key='sp500_arrows')
    show_labels=st.sidebar.checkbox(tr(english, 'Label all matched tickers', '显示全部命中股票代码'),
                   value=False,key='sp500_labels',
                   help=tr(english, 'Keep off for dense maps; hover still reveals ticker and date.',
                           '匹配多时建议关闭，悬停仍可查看代码与日期。'))
    meta=load_stock_manifest()
    st.title(tr(english, 'S&P500 · RRG Trajectories', 'S&P500 · RRG 历史轨迹'))
    st.caption(tr(english,
        f'As of {asof.date()} · SPY benchmark · {method_label(method,english)} · '
        f'{period}D observation · Tail {tail} · Yahoo Finance',
        f'研究日期 {asof.date()} · SPY统一基准 · {method_label(method,english)} · '
        f'观察周期{period}日 · 尾长{tail}日 · Yahoo Finance'))
    if asof>pd.Timestamp(meta.get('latest_session','1900-01-01')):
        st.warning(tr(english, f'Stock snapshot ends {meta.get("latest_session")}; the selected date may be incomplete.',
                           f'股票快照最新交易日为{meta.get("latest_session")}，当前研究日可能不完整。'))
    try:
        expected=pd.Timestamp(last_safe_session(buffer_minutes=20))
        if last<expected:
            st.warning(tr(english, f'Data may be stale: latest {last.date()}, expected {expected.date()}.',
                           f'行情可能滞后：最新 {last.date()}，预期 {expected.date()}。'))
    except Exception:
        pass
    st.caption(tr(english,
        'Historical paths default to actual Improving → Leading or Lagging → Improving crossings. '
        'Filter groups use AND; selections within each group use OR. No automatic path scoring or display cap. '
        'Unmatched tails stay light grey; matched tails use the ETF quadrant palette.',
        '历史路径默认筛选实际发生 Improving → Leading 或 Lagging → Improving 的尾线。'
        '不同筛选项采用 AND，多选内部采用 OR。没有自动轨迹评分和数量上限。'
        '未命中的真实尾线保持浅灰色，命中尾线沿用ETF象限颜色。'))
    snap=snapshot(signals,asof,calendar,period,universe,caps)
    if snap.empty:
        st.warning(tr(english, 'No valid S&P500 observations on the selected date.', '所选日期没有有效S&P500结果。'))
        return
    active=snap.loc[snap.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    desc=trajectory_descriptors(signals,asof,calendar,tail)
    cap_count=int(snap.market_cap.notna().sum())
    cap_requested=(mincap>0 or has_max)
    cap_available=int(active.market_cap.notna().sum())>0
    if not cap_available:
        st.warning(tr(english,
            f'Yahoo market-cap observations are unavailable (0/{len(snap)}). '
            'Market-cap bounds are temporarily NOT applied; path, direction, quadrant and sector filters remain active. '
            'Market-cap filtering resumes when Yahoo snapshots become available.',
            f'当前研究日没有可用Yahoo市值记录（0/{len(snap)}）。'
            '市值筛选暂时不可用，下面仅按历史路径、方向、象限和行业着色；'
            '**市值条件没有生效**。市值更新成功后自动恢复。'))
    elif cap_requested and cap_count<len(snap):
        st.info(tr(english, f'Market cap covers {cap_count}/{len(snap)} securities; missing values do not satisfy active cap bounds.',
                      f'市值仅覆盖 {cap_count}/{len(snap)} 条证券；市值缺失的证券不符合已启用的市值条件。'))
    applied_min_cap=mincap if cap_available else 0
    applied_max_cap=(maxcap if has_max else None) if cap_available else None
    eligible=filter_snapshot(active,applied_min_cap,applied_max_cap,sectors,end_quads)
    eligible=eligible.merge(desc,on='ticker',how='left',validate='one_to_one')
    eligible['complete_tail']=eligible.complete_tail.fillna(False).astype(bool)
    matched_desc=filter_trajectories(eligible,paths,path_rule,movements,end_quads)
    matched=matched_desc.sort_values(['sector','ticker']).copy()
    a,b,c,d=st.columns(4)
    a.metric(tr(english, 'Valid S&P500 trails', '有效S&P500轨迹'),len(active))
    b.metric(tr(english, 'All filters matched', '匹配全部条件'),len(matched))
    c.metric(tr(english, 'Unmatched grey trails', '浅灰色未匹配'),len(active)-len(matched))
    d.metric(tr(english, 'Market-cap coverage', '市值有记录'),f'{cap_count}/{len(snap)}')
    st.caption(tr(english,
        'Market-cap filters use dated Yahoo snapshots, never future values. Historical RRG uses '
        'the current constituent universe; it is not a point-in-time unbiased backtest.',
        '市值使用有日期的Yahoo快照，不使用未来市值。'
        '历史RRG使用当前成分名单回看，不属于历史无偏回测。'))
    fig=trajectory_chart(active,signals,asof,calendar,tail,matched.ticker.tolist(),
                         show_context=show_context,show_labels=show_labels,
                         show_arrows=show_arrows,height=700,english=english)
    fig.update_layout(clickmode='event+select')
    event=st.plotly_chart(fig,use_container_width=True,on_select='rerun',
                          selection_mode=['points','box','lasso'],key='sp500_path_map')
    selected=_selection_from_plot(event,set(matched.ticker))
    st.caption(tr(english,
        f'{len(matched)} complete colored trajectories (no display cap). Other trajectories remain grey. '
        'Hover for ticker/date/RRG coordinates; select a colored endpoint for details.',
        f'当前共有 {len(matched)} 条彩色完整轨迹，没有数量上限；其他轨迹为浅灰色。'
        '悬停查看代码、日期和RRG坐标；选择彩色末端可展开详情。'))
    st.subheader(tr(english, 'Filtered trajectories (all matches; no automatic ranking)',
                       '筛选结果（全部列出，不自动排名选股）'))
    _table(matched,asof,tail,english)
    options=matched.ticker.tolist()
    additional=st.multiselect(tr(english, 'Inspect matched tickers (up to 5)',
                                   '查看筛选结果中的详细走势（最多5只）'),options,
                     max_selections=5,key='sp500_detail',
                     help=tr(english, 'Choose after inspecting trajectories; selection does not change map highlights.',
                             '先根据轨迹筛选，再查看价格；不会改变地图彩线。'))
    chosen=list(dict.fromkeys(selected+additional))[:5]
    _details(signals,chosen,asof,calendar,period,matched,english)
    with st.expander(tr(english, 'Filter definitions & data quality', '筛选规则与数据质量')):
        st.markdown(tr(english,
          '**Historical path:** Based on the daily quadrant sequence inside the selected tail. '
          'Actual crossing means adjacent sessions A→B; start→end compares endpoints only. '
          'Remains in A requires never leaving; a departure and return is distinct. Missing history is excluded from colored trails.',
          '**历史路径**：按尾长内真实象限序列判断。实际发生过要求相邻交易日由A进入B；'
          '起点→末端只比较两端。持续A不得中途离开；离开后返回另行标记。缺失历史不着色。'))
        st.markdown(tr(english,
          '**Direction:** Determined from net ΔX / ΔY over the displayed tail. Describes relative-to-SPY movement, '
          'not absolute stock price direction or a trade signal.',
          '**运动方向**：按尾线首末ΔX/ΔY判断，描述相对SPY的走势，不代表绝对价格或买卖建议。'))
        st.markdown(tr(english,
          '**Filter logic:** AND across path, direction, end quadrant, GICS sector and market cap; '
          'OR inside each multi-select; empty means unrestricted. Does not change RRG, returns or sector ranks.',
          '**筛选规则**：路径、方向、末端象限、GICS行业和市值之间是 AND；多选内部是 OR；'
          '空选项代表不限。不会改变原RRG、收益及行业排名。'))
        st.markdown(tr(english,
          '**Data limits:** Current constituent roster is not point-in-time historical membership. '
          'Dated Yahoo market-cap snapshots are not backfilled using future information.',
          '**数据限制**：当前成分名单不是完整历史PIT记录；市值来自Yahoo历史采集快照，'
          '不会用未来值填补旧日期。'))
        st.json(meta)
