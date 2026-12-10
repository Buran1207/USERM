"""USERM V2.3 — bilingual ETF / S&P500 rotation and trajectory-first S&P500 rotation.

RRG-style 10/30/9 SMA is a transparent approximation, NOT licensed JdK.
All data are offline EOD. ETF algorithms are preserved; no ML or trading engine.
"""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from userm.benchmarks import load_spy
from userm.data import load_quotes, load_etf_master, manifest, table
from userm.config import DATA
from scripts.refresh_data import last_safe_session
from userm.rrg import (RRG_SMA, METHOD_LABELS,
                       attach_common_rrg)
from userm.signals import calculate_etf_signals, latest_table, window_series
from userm.ui import CSS, tt, fmt_pct, figstyle, rotation_map, price_chart, table_download
from userm.i18n import tr, etf_group, etf_name, etf_column_name, rrg_method as method_label

st.set_page_config(page_title='USERM | ETF / S&P500 Rotation', page_icon='📈',
                   layout='wide', initial_sidebar_state='expanded')
st.markdown(CSS, unsafe_allow_html=True)

# Shared language selector appears on BOTH pages and survives universe switches.
# Language changes affect presentation only, never stored RRG filter identifiers.
lang = st.sidebar.selectbox('Language / 语言', ['English', '中文'],
                            index=0, key='userm_language')
english = lang == 'English'
market_mode = st.sidebar.radio(tr(english, 'Universe', '研究范围'), ['ETF', 'S&P500'],
                               horizontal=True, index=0, key='userm_universe')
if market_mode == 'S&P500':
    from userm.stock_app import render
    render(english=english)
    st.stop()


@st.cache_data(show_spinner=False)
def cached_etfs(snapshot_version):
    master = load_etf_master()
    quotes = load_quotes('etfs')
    return calculate_etf_signals(quotes, master), master, quotes


def show_records(data: pd.DataFrame, columns: dict, pct_cols=(), round_cols=(), height=350):
    if data.empty:
        st.info(tr(english, 'No eligible data', '没有符合条件的数据'))
        return
    shown = data[list(columns)].rename(columns=columns).copy()
    for col in pct_cols:
        alias = columns.get(col, col)
        if alias in shown:
            shown[alias] = shown[alias].map(fmt_pct)
    for col in round_cols:
        alias = columns.get(col, col)
        if alias in shown:
            shown[alias] = shown[alias].map(lambda v: f'{v:.2f}' if pd.notna(v) else '—')
    if english:
        for source, display in columns.items():
            if source == 'name_zh' and display in shown:
                shown[display] = shown[display].map(lambda v: etf_name(v, english))
            elif source == 'group' and display in shown:
                shown[display] = shown[display].map(lambda v: etf_group(v, english))
        shown = shown.rename(columns={c: etf_column_name(c) for c in shown.columns})
    st.dataframe(shown, use_container_width=True, hide_index=True, height=height)


try:
    revision = tuple((DATA / name).stat().st_mtime_ns for name in (
        "etf_prices.csv.gz", "etfs.csv", "snapshot_manifest.json"))
    base_signals, master, quotes = cached_etfs(revision)
    spy = load_spy()
except Exception as error:
    st.error(tr(english, f'Unable to load ETF or benchmark: {error}', f'行情加载失败：{error}'))
    st.stop()

calendar = pd.DatetimeIndex(sorted(base_signals.date.unique()))
if calendar.empty:
    st.error(tr(english, 'ETF price history is empty', 'ETF行情为空'))
    st.stop()
latest = calendar.max()
quality = manifest()

with st.sidebar:
    st.markdown('<span style="color:#b98d8f;font-size:12px;letter-spacing:2px;font-weight:800">USERM · V2.3</span>',
                unsafe_allow_html=True)
    st.markdown('### US ETF ROTATION')
    pages = ['ETF市场总览', 'ETF轮动地图', '方法与数据质量']
    page = st.radio(tr(english, 'Workspace', '工作页面'), pages, format_func=lambda value: tt(value, english))
    requested = st.date_input(tr(english, 'As of', '研究日期'), value=latest.date(),
                              min_value=calendar.min().date(), max_value=latest.date())
    req = pd.Timestamp(requested)
    asof = calendar[calendar <= req].max()
    if asof != req:
        st.caption(tr(english, f'Non-trading date; using {asof.date()}', f'非交易日，回退至：{asof.date()}'))
    period = st.slider(tr(english, 'Observation period (sessions)', '观察周期（交易日）'), 1, 60, 20, 1,
                       help=tr(english, 'Only affects peer-group returns, excess and ranks; RRG coordinates do not change.',
                               '仅影响ETF组内收益、超额、排名，不影响RRG横纵轴。'))
    family = st.selectbox(tr(english, 'ETF family', 'ETF分组'), ['全部','行业','科技主题','行业细分'],
                          format_func=lambda value: etf_group(value, english))
    st.divider()
    st.markdown(tr(english, '**RRG / Rotation Map**', '**RRG / 轮动地图**'))
    st.caption(tr(english, 'Fixed RRG benchmark: SPY (S&P500 ETF)', '统一基准：SPY（S&P500 ETF）'))
    rrg_method = RRG_SMA  # Fixed formula; no user-selectable EMA method.
    tail_length = st.slider(tr(english, 'Trajectory tail (prior sessions)', '轨迹尾长（历史交易日）'), 1, 40, 4, 1,
                            help=tr(english, 'N prior sessions plus the current point; does not change RRG coordinates.',
                                    '显示之前N个交易日+当前点；不改变RS-Ratio或RS-Momentum。'))
    if spy is None:
        st.warning(tr(english, 'Missing data/spy_prices.csv.gz. RRG is unavailable; no proxy benchmark is substituted.',
                      '缺少 data/spy_prices.csv.gz。RRG暂不可用，不使用其他ETF代替SPY。'))
    else:
        st.caption(f'SPY EOD: {spy.index.min().date()} — {spy.index.max().date()}')
    st.caption(f'ETF latest: {latest.date()}')
    st.caption(f"{tr(english, 'Source', '行情来源')}: {quality.get('source', 'Unknown')}")
    st.caption(tr(english, 'Completed EOD bars only; no live/intraday data.', '仅使用已完成日线，不使用盘中数据。'))

# SPY is intentionally excluded from the 29-ETF target universe and rankings.
bench = spy.rename('close') if spy is not None else pd.Series(dtype=float, name='close')
benchmark_label = 'SPY · S&P 500 ETF (not $SPX)'

try:
    signals = attach_common_rrg(base_signals, quotes, table('etf_codes.csv'), bench,
                                method=rrg_method)
except Exception as err:
    st.error(tr(english, f'Unable to calculate RRG: {err}', f'RRG计算出错：{err}'))
    st.stop()

snapshot = latest_table(signals, asof, calendar, observation_days=period)
if set(master.etf) - set(snapshot.etf):
    missing_etfs = sorted(set(master.etf) - set(snapshot.etf))
    st.warning(tr(english,
        f"{len(missing_etfs)} ETFs are awaiting their first Yahoo EOD backfill: {', '.join(missing_etfs)}. "
        "Run USERM public EOD refresh after pushing the new ETF list.",
        f"新增ETF尚未完成首次Yahoo历史取数（{len(missing_etfs)}只）：{', '.join(missing_etfs)}。"
        "请在推送后运行 USERM public EOD refresh。"))
if family != '全部':
    snapshot = snapshot[snapshot.group == family].copy()
fresh = snapshot[snapshot.fresh].copy()
rrg_available = fresh.dropna(subset=['rs_ratio','rs_momentum'])

st.markdown('<div class="tag">USERM | 29 ETF RELATIVE ROTATION</div>', unsafe_allow_html=True)
st.title(tt(page, english))
st.caption(f'{len(master)} ETF · EOD {asof:%Y-%m-%d} · Performance window {period} sessions · '
           f'RRG Daily / Tail {tail_length} / benchmark {benchmark_label} · No ML')
if asof == latest:
    try:
        expected = pd.Timestamp(last_safe_session(buffer_minutes=20))
        if latest < expected:
            st.warning(tr(english, f'Data is behind the latest completed session {expected.date()}; showing {latest.date()}.',
                           f'行情尚未更新至 {expected.date()}；当前显示 {latest.date()}。'))
        if spy is None or spy.index.max() != latest:
            st.error(tr(english, 'SPY and ETF dates are misaligned; check the EOD workflow.', 'SPY与ETF行情日期不一致；请检查云端更新日志。'))
    except Exception as exc:
        st.warning(tr(english, f'Unable to verify latest session: {exc}', f'无法确认最新交易日：{exc}'))
if spy is None:
    st.warning(tr(english, 'SPY is unavailable. ETF peer returns remain valid, but RRG coordinates require the SPY EOD file.',
                  'SPY基准未导入，组内收益和排名正常；RRG坐标暂不可用。'))
elif asof not in spy.index:
    st.warning(tr(english, 'SPY close is missing on the selected date; no forward-filled benchmark is used.',
                  '研究日缺少SPY收盘记录，不会用上一交易日数据填充。'))

if page == 'ETF市场总览':
    metrics = st.columns(4)
    metrics[0].metric(tr(english, 'Valid ETFs', '有效ETF / Valid ETFs'), f'{len(fresh)}/{len(master)}')
    metrics[1].metric(tr(english, f'{period}D positive excess', f'{period}日正超额'), int((fresh.rel_window > 0).sum()))
    metrics[2].metric(tr(english, 'RRG Leading', 'RRG领先 / Leading RS'), int((rrg_available.rs_ratio >= 100).sum()))
    metrics[3].metric(tr(english, 'RRG Improving', 'RRG改善 / Improving'), int((rrg_available.quadrant == 'IMPROVING').sum()))
    st.info(tr(english,
        f'Peer rank: {period}D return less equal-weight return of other ETFs in the same group. '
        f'RRG: all ETFs use {benchmark_label}, {method_label(rrg_method, english)}. '
        'These are independent measures; no blended score.',
        f'组内排名：{period}日ETF收益减同组其他ETF等权收益。'
        f'RRG：全部ETF统一对比{benchmark_label}，采用{method_label(rrg_method, english)}。'
        '两者是不同问题，不混合评分。'))
    show_records(fresh, {
        'etf':'ETF', 'name_zh':'方向', 'group':'分组', 'rotation_rank':'组内名次',
        'ret_window':f'{period}日收益', 'rel_window':f'{period}日超额',
        'rotation_score':'组内相对分位', 'quadrant':'RRG象限',
        'rs_ratio':'RRG X (近似)', 'rs_momentum':'RRG Y (近似)', 'rvol_20':'20日量比',
    }, pct_cols=['ret_window','rel_window'],
        round_cols=['rotation_rank','rotation_score','rs_ratio','rs_momentum','rvol_20'], height=490)
    st.download_button(tr(english, 'Download ETF table CSV', '下载ETF面板 CSV'), data=table_download(fresh),
                       file_name=f'USERM_ETF_{period}D_{asof.date()}.csv', mime='text/csv')
    left, right = st.columns([1.3, 1])
    with left:
        st.subheader(tr(english, f'{period}D ETF peer-group excess return', f'{period}日ETF组内相对收益'))
        ranked = fresh.sort_values('rel_window', ascending=False).copy()
        ranked['excess_pp'] = ranked.rel_window * 100
        fig = go.Figure(go.Bar(x=ranked.excess_pp, y=ranked.etf, orientation='h',
                        marker_color=['#288973' if value >= 0 else '#B95C68' for value in ranked.excess_pp]))
        fig.update_layout(yaxis=dict(autorange='reversed'), xaxis_title='Excess return (percentage points)')
        st.plotly_chart(figstyle(fig, 510), use_container_width=True)
    with right:
        st.subheader(tr(english, 'RRG quadrant distribution', 'RRG象限分布'))
        counts = rrg_available.groupby(['group','quadrant']).size().reset_index(name=tr(english, 'ETF count', 'ETF数'))
        if not counts.empty:
            if english:
                counts['group'] = counts['group'].map(lambda v: etf_group(v, english))
            import plotly.express as px
            fig = px.bar(counts, x='group', y=tr(english, 'ETF count', 'ETF数'), color='quadrant', barmode='stack',
                         category_orders={'quadrant':['LEADING','IMPROVING','WEAKENING','LAGGING','NA']},
                         color_discrete_map={
                           'LEADING':'#207A65', 'IMPROVING':'#3478B0',
                           'WEAKENING':'#C48E43', 'LAGGING':'#B04A52', 'NA':'#B0B7C3'})
            st.plotly_chart(figstyle(fig, 365), use_container_width=True)
        st.caption(tr(english, 'RRG describes relative trends, not trading signals.', 'RRG描述相对趋势，不是交易信号。'))
    st.subheader(tr(english, 'ETF price and peer-group excess return', 'ETF价格与组内超额收益'))
    symbols = snapshot.etf.tolist()
    if symbols:
        selected = st.selectbox(tr(english, 'ETF symbol', '研究ETF / Symbol'), symbols)
        g = window_series(signals, selected, asof, calendar, period)
        st.plotly_chart(price_chart(g, selected, period), use_container_width=True)

elif page == 'ETF轮动地图':
    st.info(tr(english,
        'Daily RRG-style map with SPY as benchmark (not $SPX). '
        'Default approximation: X=100×SMA10(RS)/SMA30(RS), Y=100×X/SMA9(X). '
        'Not the proprietary JdK formula; tail length only affects display.',
        '参照StockCharts的Daily展示方式，基准为SPY。默认公开近似：'
        'X=100×SMA10(RS)/SMA30(RS)，Y=100×X/SMA9(X)。'
        '并非官方JdK公式；尾长只影响展示。'))
    if spy is None:
        st.warning(tr(english, 'SPY EOD data unavailable; RRG cannot be computed.',
                      '当前没有SPY数据，不能计算RRG坐标。'))
    # Reference benchmark sparkline: last 3 calendar months, not calculation history.
    preview = bench.loc[(bench.index <= asof) & (bench.index >= asof-pd.DateOffset(months=3))].dropna()
    if not preview.empty:
        small = go.Figure(go.Scatter(x=preview.index, y=preview.values, mode='lines',
                                     line=dict(color='#263e56',width=2), name=benchmark_label))
        small.update_layout(title=tr(english, f'{benchmark_label} · 3-month preview', f'{benchmark_label} · 最近3个月展示窗口'), showlegend=False)
        st.plotly_chart(figstyle(small, 180), use_container_width=True)
    symbols = rrg_available.etf.tolist()
    selected = st.multiselect(tr(english, 'Show ETF trajectories', 'RRG展示ETF / Symbols'), symbols, default=symbols,
                              max_selections=max(1, len(symbols)))
    trails = signals[(signals.etf.isin(selected)) & (signals.date <= asof)].groupby(
        'etf', group_keys=False).tail(tail_length + 1)
    current = snapshot[snapshot.etf.isin(selected)].copy()
    if rrg_available.empty:
        st.warning(tr(english, 'Insufficient benchmark/history to generate RRG coordinates.',
                      '当前日期缺少RRG计算所需历史行情，无法生成坐标。'))
    else:
        st.plotly_chart(rotation_map(current, trails, english), use_container_width=True)
    st.caption(tr(english,
        f'Benchmark: {benchmark_label}; formula: {method_label(rrg_method, english)}. '
        f'Tail {tail_length} = {tail_length} prior sessions plus today. Not official JdK values.',
        f'RRG统一基准：{benchmark_label}；方法：{method_label(rrg_method, english)}。'
        f'尾长{tail_length}＝此前{tail_length}个交易日+当日；非官方JdK数值。'))
    show_records(rrg_available, {
        'etf':'ETF','name_zh':'方向','quadrant':'象限',
        'rs_ratio':'RRG X (近似)','rs_momentum':'RRG Y (近似)',
        'ret_window':f'{period}日收益','rel_window':f'{period}日组内超额',
        'rotation_rank':'组内名次',
    }, pct_cols=['ret_window','rel_window'],
        round_cols=['rs_ratio','rs_momentum','rotation_rank'], height=490)
    st.caption(tr(english, 'Improving means stronger relative momentum, not necessarily a rising ETF price.',
                   'Improving表示相对动量改善，不代表ETF绝对价格上涨。'))

elif page == '方法与数据质量':
    st.subheader(tr(english, 'Two independent research measures', '两套独立研究口径'))
    st.markdown(tr(english,
        '**ETF peer-group alpha rank (existing rules):** Return over the selected 1–60 sessions '
        'minus the equal-weight return of all other ETFs in its peer group. '
        'Independent of the RRG benchmark and tail length.',
        '**ETF组内Alpha排名（保留原逻辑）：** 同组其他ETF的每日等权收益基准，'
        '所选周期1–60日超额收益排序；不受RRG基准及尾长影响。'))
    st.latex(r'A_{i,n}=\left(\frac{P_{i,t}}{P_{i,t-n}}-1\right)-\left(\frac{B_{i,t}}{B_{i,t-n}}-1\right)')
    st.markdown(tr(english, f'**Common RRG benchmark ({benchmark_label}):** Each ETF is compared with the same SPY price series.',
                     f'**统一基准RRG（当前{benchmark_label}）：** 每只ETF独立计算与同一基准的原始相对价格。'))
    st.latex(r'RS_{i,t}=P_{ETF_i,t}/P_{benchmark,t}')
    st.markdown(tr(english, '**Fixed RRG SMA (10/30/9):**', '**固定RRG SMA（10/30/9）：**'))
    st.latex(r'X_t=100\frac{SMA_{10}(RS_t)}{SMA_{30}(RS_t)},\quad Y_t=100\frac{X_t}{SMA_{9}(X_t)}')

    st.markdown(tr(english,
        '**Daily points, tail and display range:** One new point per market session; tail length '
        'controls visible historical points only. The three-month chart window never truncates '
        'the data used in RRG computation (history begins in 2020).',
        '**日线、尾长、范围：** 每天1个新点；轨迹尾长只影响展示。'
        '3个月的图表范围不改变历史计算，仍使用2020年以来数据。'))
    st.markdown(tr(english, '**Proprietary StockCharts JdK parameters are not public. These coordinates are NOT official JdK values.**',
                     '**StockCharts JdK的精确平滑/标准化参数未公开；本系统并非官方JdK数值。**'))
    st.subheader(tr(english, 'Data coverage', '数据覆盖'))
    if quality:
        e=quality.get('etfs', {})
        cols = st.columns(4)
        cols[0].metric(tr(english, 'ETF quote rows', 'ETF行情行数'), f"{e.get('rows',0):,}")
        cols[1].metric(tr(english, 'ETF count', 'ETF数量'), f"{e.get('symbols_found',0)}/20")
        cols[2].metric(tr(english, 'First session', '最早交易日'), str(e.get('min_date', calendar.min().date())))
        cols[3].metric(tr(english, 'Latest session', '最新交易日'), str(e.get('max_date', latest.date())))
        st.caption(f"Snapshot generated UTC: {quality.get('generated_utc','?')}")
    if spy is None:
        st.warning(tr(english, 'SPY history unavailable. Check the EOD logs and data/spy_prices.csv.gz.',
                      '尚无SPY历史，请检查云端更新日志和 data/spy_prices.csv.gz。'))
    else:
        st.success(f'SPY ETF EOD history {len(spy):,} bars: '
                   f'{spy.index.min().date()} to {spy.index.max().date()}')
    st.dataframe(snapshot[['etf','date','age_sessions','fresh','peer_count','partition',
                           'rvol_20','rotation_rank']], use_container_width=True, hide_index=True)
    st.markdown(tr(english,
        "1. See `snapshot_manifest.json` for Yahoo data source and adjustment method; "
        "parity with StockCharts / iFinD has not been verified.\n\n"
        "2. `data/spy_prices.csv.gz` contains the actual SPY ETF benchmark with matching adjustment conventions.\n\n"
        "3. Never forward-fill missing ETF/SPY sessions or use unfinished intraday bars.\n\n"
        "4. ETF research has no ML or automatic trading engine.",
        "1. 数据供应商与前复权口径以 snapshot_manifest.json 为准；与 StockCharts、iFinD 的精确一致性未核验。\n\n"
        "2. `data/spy_prices.csv.gz` 为真实SPY基准，使用统一复权口径。\n\n"
        "3. 缺失ETF或SPY交易日不填充，不使用未完成的盘中K线。\n\n"
        "4. ETF研究不使用机器学习或自动交易。"))

st.divider()
st.caption('USERM V2.3 · ETF / S&P500 · RRG-style approximation · SPY benchmark · Completed EOD')
