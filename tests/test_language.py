"""Bilingual UI smoke tests: translations must never change actual filter values."""
from pathlib import Path
import ast
import pandas as pd

from userm.i18n import (tr, etf_name, etf_group, etf_column_name,
                        rrg_method, path_label, movement_label, path_rule_label)
from userm.trajectory import DEFAULT_PATHS, PATH_RULES, DIRECTIONS
from userm.trajectory_charts import trajectory_chart

ROOT = Path(__file__).resolve().parents[1]


def test_english_default_and_shared_across_pages():
    app = (ROOT / 'app.py').read_text(encoding='utf-8')
    assert "['English', '中文']" in app
    assert "key='userm_language'" in app
    assert "render(english=english)" in app
    # Single selector remains visible on both pages.
    assert app.count("st.sidebar.selectbox('Language / 语言'") == 1
    assert "['ETF', 'S&P500']" in app


def test_method_and_trajectory_filters_keep_stable_values():
    assert DEFAULT_PATHS == ('IMPROVING → LEADING', 'LAGGING → IMPROVING')
    for path in DEFAULT_PATHS:
        assert '→' in path_label(path, True)
        assert path_label(path, False) == path
    for movement in DIRECTIONS:
        assert movement_label(movement, False) == movement
    for rule in PATH_RULES:
        assert path_rule_label(rule, False) == rule
    assert rrg_method('SMA10_30_9', True).startswith('RRG approximation')
    assert rrg_method('EMA14_36_5', True).startswith('USERM legacy')


def test_etf_table_translates_values_and_headers_without_data_mutation():
    assert etf_name('网络安全', True) == 'Cybersecurity'
    assert etf_name('网络安全', False) == '网络安全'
    assert etf_group('科技主题', True) == 'Technology Themes'
    assert etf_column_name('20日组内超额') == '20D peer excess return'
    assert etf_column_name('RRG象限') == 'RRG quadrant'
    assert tr(True, 'English', '中文') == 'English'
    assert tr(False, 'English', '中文') == '中文'


def test_stock_source_uses_format_func_not_translation_of_underlying_values():
    page = (ROOT / 'userm/stock_app.py').read_text(encoding='utf-8')
    assert 'format_func=lambda value:path_label(value, english)' in page
    assert 'format_func=lambda value:movement_label(value,english)' in page
    assert 'format_func=lambda value:path_rule_label(value, english)' in page
    assert 'default=list(DEFAULT_PATHS)' in page
    assert 'cap_available' in page and 'applied_min_cap' in page


def test_bilingual_chart_does_not_shift_coordinates():
    dt = pd.bdate_range('2026-11-02', periods=4)
    s = pd.DataFrame({'date':dt, 'ticker':['AAA']*4,
                      'rs_ratio':[99.5,99.7,100.1,100.2],
                      'rs_momentum':[100.1,100.1,100.1,100.1]})
    cur = s.tail(1).copy()
    cur['fresh'] = True
    cur['quadrant'] = 'LEADING'
    fig_en = trajectory_chart(cur, s, dt[-1], dt, 3, ['AAA'],
                              show_arrows=False, english=True)
    fig_zh = trajectory_chart(cur, s, dt[-1], dt, 3, ['AAA'],
                              show_arrows=False, english=False)
    assert 'Historical RRG trajectories' in fig_en.layout.title.text
    assert '历史轨迹' in fig_zh.layout.title.text
    assert [list(x.x) for x in fig_en.data] == [list(x.x) for x in fig_zh.data]


def test_all_modified_pyfiles_parse():
    for p in ('app.py','userm/i18n.py','userm/stock_app.py','userm/trajectory_charts.py'):
        ast.parse((ROOT / p).read_text(encoding='utf-8'))
