"""S&P500 trajectory-first Streamlit workspace; ETF workspace remains untouched.

Investment workflow: detect trajectories across all valid constituents ->
visualise paths -> inspect discovered names. No preselected stock is needed.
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
from .trajectory import (PATTERN_ORDER, POSITIVE_PATTERNS, PATTERN_EXPLANATIONS,
                         trajectory_metrics, prioritized)
from .trajectory_charts import (trajectory_chart, matrix_chart, replay_chart,
                                COLORS)
from .ui import figstyle
from .config import DATA
from scripts.refresh_data import last_safe_session

QUADRANTS=['LEADING','IMPROVING','WEAKENING','LAGGING']
MODES=['轨迹机会扫描','行业轨迹矩阵','全市场轨迹回放']


@st.cache_data(show_spinner=False)
def prepared(version, method):
    universe=load_universe()
    bars=load_stock_bars()
    caps=load_caps()
    spy=load_spy()
    if spy is None:
        return universe,bars,caps,None,pd.DataFrame()
    signals=stock_signals(bars,universe,spy,method)
    return universe,bars,caps,spy,signals


def _detail(signals, selected, asof, calendar, period, snap):
    if not selected:
        st.caption('从地图轨迹或自动识别结果中选出代码后，这里展示详细研究图。')
        return
    st.subheader('轨迹发现后的详情研究')
    for code in selected[:5]:
        s=snap[snap.ticker==code]
        if s.empty:continue
        r=s.iloc[0]
        st.markdown(f'**{code} · {r.get("name","")}** · {r.get("sector","")} · '
                    f'{r.get("trajectory_type","其他轨迹")}')
        history=window_series(signals,code,asof,calendar,period)
        if history.empty:continue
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


def _table(frame, asof):
    if frame.empty:
        st.info('当前筛选条件下没有符合要求的轨迹。可以扩大市值区间或增加轨迹类型。')
        return
    cols=['ticker','name','sector','trajectory_type','start_quadrant','end_quadrant',
          'dx5','dy5','up_right_days','market_cap','cap_asof','ret_window',
          'rel_window','rotation_rank','rs_ratio','rs_momentum']
    shown=frame[[k for k in cols if k in frame]].copy()
    shown=shown.rename(columns={'ticker':'代码','name':'公司','sector':'GICS行业',
      'trajectory_type':'轨迹形态','start_quadrant':'5日前象限','end_quadrant':'当前象限',
      'dx5':'5日ΔX','dy5':'5日ΔY','up_right_days':'5日右上推进天数',
      'market_cap':'市值（十亿美元）','cap_asof':'市值观察日',
      'ret_window':'观察期绝对收益','rel_window':'观察期行业超额',
      'rotation_rank':'行业排名','rs_ratio':'RRG X','rs_momentum':'RRG Y'})
    if '市值（十亿美元）' in shown:
        shown['市值（十亿美元）']=shown['市值（十亿美元）']/1e9
    for k in ['5日ΔX','5日ΔY','RRG X','RRG Y']:
        if k in shown:shown[k]=shown[k].round(3)
    for k in ['观察期绝对收益','观察期行业超额']:
        if k in shown:shown[k]=shown[k].map(lambda v:f'{v:+.2%}' if pd.notna(v) else '—')
    st.dataframe(shown,use_container_width=True,hide_index=True,height=410)
    st.download_button('下载轨迹发现结果 CSV',shown.to_csv(index=False).encode('utf-8-sig'),
        file_name=f'USERM_SP500_TRAJECTORIES_{asof.date()}.csv',mime='text/csv')


def _selection_from_plot(event, eligible):
    codes=[]
    if not event:return codes
    selection=getattr(event,'selection',None)
    if not selection:return codes
    points=selection.get('points',[]) if isinstance(selection,dict) else getattr(selection,'points',[])
    for item in points:
        custom=item.get('customdata') if isinstance(item,dict) else None
        if isinstance(custom,(list,tuple)) and custom:
            code=str(custom[0])
            if code in eligible and code not in codes:codes.append(code)
    return codes


def render():
    st.sidebar.markdown('### S&P500')
    files=sorted(STOCKS.glob('stock_prices_*.csv.gz')) if STOCKS.exists() else []
    required=[STOCKS/'universe.csv',STOCKS/'stock_manifest.json']
    if not files or not all(x.exists() for x in required):
        st.title('S&P500 · Trajectory Rotation')
        st.info('S&P500历史行情尚未建库。请在 GitHub Actions 中运行 USERM S&P500 EOD，'
                '首次选择 bootstrap；日常模式为 daily。此页面不会影响 ETF。')
        st.code('data/stocks/universe.csv\ndata/stocks/stock_prices_2020.csv.gz\n'
                'data/stocks/stock_manifest.json',language='text')
        return
    version=tuple((str(p),p.stat().st_mtime_ns,p.stat().st_size) for p in
                  [*files,*required,STOCKS/'market_caps.csv.gz',DATA/'spy_prices.csv.gz'] if p.exists())
    method=st.sidebar.selectbox('RRG计算方法',[RRG_SMA,RRG_LEGACY],
                                format_func=lambda x:METHOD_LABELS[x])
    with st.spinner('读取S&P500行情，计算既有RRG与组内排名...'):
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
                       help='只影响收益/行业排名；不改变RRG坐标。')
    tail=st.sidebar.slider('地图尾长（历史交易日）',1,40,10,key='sp500_tail',
                      help='1代表前一交易日到今天，共2个轨迹节点。')
    mode=st.sidebar.radio('轨迹地图模式',MODES,key='sp500_view',index=0)
    st.sidebar.divider()
    st.sidebar.markdown('**显示范围**')
    mincap=st.sidebar.number_input('最低市值（十亿美元）',min_value=0.,value=0.,step=10.,key='sp500_min_cap')
    has_max=st.sidebar.checkbox('启用市值上限',value=False,key='sp500_cap_upper_enabled')
    maxcap=st.sidebar.number_input('最高市值（十亿美元）',min_value=0.,value=1000.,step=10.,
                                  disabled=not has_max,key='sp500_max_cap')
    all_sectors=sorted(universe.sector.dropna().unique().tolist())
    sectors=st.sidebar.multiselect('GICS行业（留空=全部）',all_sectors,key='sp500_sectors')
    quadrants=st.sidebar.multiselect('当前RRG象限（留空=全部）',QUADRANTS,key='sp500_quadrants')
    if has_max and maxcap < mincap:
        st.error('最高市值不能低于最低市值。')
        return
    meta=load_stock_manifest()
    st.title('S&P500 · Trajectory Discovery')
    st.caption(f'研究日期 {asof.date()} · SPY统一基准 · {METHOD_LABELS[method]} · '
               f'观察期{period}交易日 · 尾长{tail}交易日 · Yahoo Finance')
    if asof>pd.Timestamp(meta.get('latest_session','1900-01-01')):
        st.warning(f'股票快照最新交易日为{meta.get("latest_session")}，当前研究日可能不完整。')
    try:
        expected=pd.Timestamp(last_safe_session(buffer_minutes=20))
        if last<expected:
            st.warning(f'行情可能滞后：最新 {last.date()}，交易日历预期 {expected.date()}。')
    except Exception:
        pass
    st.info('先通过轨迹识别方向与象限变化，再进入详情。市值筛选不会改变RRG坐标或行业排名。'
            '历史回看使用当前成分名单，不具备成分股PIT；历史市值只能使用已保存的当时快照。')
    snap=snapshot(signals,asof,calendar,period,universe,caps)
    if snap.empty:
        st.warning('所选日期没有有效的S&P500结果。')
        return
    filtered=filter_snapshot(snap,mincap,maxcap if has_max else None,sectors,quadrants)
    fresh=filtered[filtered.fresh].dropna(subset=['rs_ratio','rs_momentum']).copy()
    descriptors=trajectory_metrics(signals,asof,calendar,lookback=5)
    fresh=fresh.merge(descriptors,on='ticker',how='left',validate='one_to_one')
    columns=st.columns(4)
    columns[0].metric('筛选范围',len(filtered))
    columns[1].metric('有效RRG轨迹',len(fresh))
    columns[2].metric('改善类轨迹',int(fresh.trajectory_type.isin(POSITIVE_PATTERNS).sum()))
    columns[3].metric('Yahoo市值覆盖',f'{snap.market_cap.notna().sum()}/{len(snap)}')
    st.caption(f'行情完整覆盖 {meta.get("fresh_symbols","—")}/{meta.get("universe_count",len(universe))}；'
               '缺失市值不会自动按0处理；轨迹形态只描述RRG变化，不是新交易评分。')
    if fresh.empty:
        st.warning('此日期/市值/行业/象限筛选没有有效轨迹。')
        return
    st.subheader(mode)
    selection=[]
    candidate_frame=pd.DataFrame()
    if mode=='轨迹机会扫描':
        selector=st.multiselect('自动扫描的轨迹形态',list(PATTERN_ORDER),
                                default=list(POSITIVE_PATTERNS),key='sp500_patterns',
                                help='默认找推进/启动/进入领先类；不需要先选择股票。')
        display_limit=st.select_slider('地图自动展示多少条重点轨迹',options=[10,20,30,40,50],
                                       value=30,key='sp500_limit')
        candidate_frame=prioritized(fresh,selector,limit=len(fresh))
        focus=prioritized(fresh,selector,display_limit).ticker.tolist()
        fig=trajectory_chart(fresh,signals,asof,calendar,tail,focus,
                             show_context=True,height=680)
        fig.update_layout(clickmode='event+select')
        event=st.plotly_chart(fig,use_container_width=True,on_select='rerun',
                             selection_mode=['points','box','lasso'],key='sp500_traj_scan')
        selection=_selection_from_plot(event,set(fresh.ticker))
        st.caption(f'灰色细线：其余{len(fresh)-len(focus)}条轨迹；彩色完整尾线：自动识别的{len(focus)}条。'
                   '鼠标悬停查看路径和日期，点选轨迹节点可打开下方详情。')
        with st.expander('轨迹类型判定规则（只使用原有RRG的X/Y）'):
            for name in PATTERN_ORDER:
                st.markdown(f'- **{name}**：{PATTERN_EXPLANATIONS[name]}')
            st.caption('默认以5个交易日前与今天比较；形态优先级 → 右上推进天数 → 5日ΔX排序，'
                       '不构造额外投资评分。')
    elif mode=='行业轨迹矩阵':
        fig=matrix_chart(fresh,signals,asof,calendar,tail,top_per_sector=3)
        st.plotly_chart(fig,use_container_width=True)
        options=sorted(fresh.sector.dropna().unique().tolist())
        sector=st.selectbox('展开一个行业的完整轨迹',options,key='sp500_matrix_sector')
        part=fresh[fresh.sector==sector]
        focus=prioritized(part,POSITIVE_PATTERNS,20).ticker.tolist()
        big=trajectory_chart(part,signals,asof,calendar,tail,focus,show_context=True,height=610)
        big.update_layout(clickmode='event+select')
        event=st.plotly_chart(big,use_container_width=True,on_select='rerun',
                             selection_mode=['points','box','lasso'],key='sp500_matrix_focus')
        selection=_selection_from_plot(event,set(part.ticker))
        candidate_frame=prioritized(part,POSITIVE_PATTERNS,limit=len(part))
        st.caption('每张小地图展示行业全体轨迹；彩线由系统在行业内按轨迹形态自动发现。'
                   '下方放大图仍然不需要预选股票。')
    else:
        days=st.select_slider('回放最近多少个交易日',options=[5,10,20],value=10,
                              key='sp500_replay_days')
        replay_tail=min(tail,10)  # protect free Streamlit renderer from huge 20-frame payload
        st.caption(f'固定所选研究日的股票/市值范围，播放前{days}个交易日至研究日；'
                   f'逐帧显示全市场最近{replay_tail}日的尾线，并重新识别每一日的推进轨迹。'
                   '点击图中的 ▶ 播放；播放过程不会使用研究日之后的数据。')
        fig=replay_chart(fresh,signals,asof,calendar,days=days,tail=replay_tail,
                         focus_limit=20)
        st.plotly_chart(fig,use_container_width=True)
        candidate_frame=prioritized(fresh,POSITIVE_PATTERNS,limit=len(fresh))
        st.caption('动态图中的彩线是当日识别的形态，灰线为完整筛选范围的其他轨迹。'
                   '下方研究表使用所选研究日期，不随播放改变。')
    st.subheader('从轨迹到研究名单')
    if candidate_frame.empty:
        st.info('该模式下暂无满足识别条件的轨迹；可调整筛选条件。')
    else:
        _table(candidate_frame,asof)
    options=candidate_frame.ticker.tolist() if not candidate_frame.empty else fresh.ticker.tolist()
    selection=[x for x in selection if x in set(fresh.ticker)]
    additional=st.multiselect('从轨迹结果中查看详细价格及收益（可选，最多5只）',
                              options,max_selections=5,key=f'sp500_detail_{MODES.index(mode)}')
    chosen=list(dict.fromkeys(selection+additional))[:5]
    _detail(signals,chosen,asof,calendar,period,fresh)
    with st.expander('数据质量与方法声明'):
        st.json(meta)
        st.markdown('**计算不变**：RRG使用既有 `rrg_series`（SMA10/30/9 或 EMA14/36+5日），'
                    '行业相对收益及排名使用既有 `_one_etf` / `latest_table` 逻辑。')
        st.markdown('**研究限制**：成分名单不是历史PIT；市值是Yahoo有日期的采集快照，'
                    '历史缺失不回填未来值。Yahoo价格与市值用途须符合授权。')
