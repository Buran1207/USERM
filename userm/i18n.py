"""Presentation-only bilingual labels. Never used by RRG, rankings or data jobs.

UI filters must preserve internal identifiers across languages. In particular the
stored quadrant-path, direction and method values are not translated in state.
"""
from __future__ import annotations

ETF_GROUP_EN = {'全部': 'All', '行业': 'Sectors', '科技主题': 'Technology Themes',
                '行业细分': 'Industry Subsectors'}
ETF_NAME_EN = {
    '通信服务': 'Communication Services', '可选消费': 'Consumer Discretionary',
    '必需消费': 'Consumer Staples', '能源': 'Energy', '金融': 'Financials',
    '医疗保健': 'Health Care', '工业': 'Industrials', '原材料': 'Materials',
    '信息技术': 'Information Technology', '公用事业': 'Utilities',
    '房地产': 'Real Estate', '半导体': 'Semiconductors', '软件': 'Software',
    '网络安全': 'Cybersecurity', '人工智能': 'Artificial Intelligence',
    '云计算': 'Cloud Computing', '数据中心及数字基础设施': 'Data Centers & Digital Infrastructure',
    '机器人与自动化': 'Robotics & Automation', '量子计算': 'Quantum Computing',
    '智能电网与AI电力基础设施': 'Smart Grids & AI Power Infrastructure',
    '生物科技': 'Biotechnology', '医疗器械': 'Medical Devices',
    '制药': 'Pharmaceuticals', '医疗服务与保险': 'Health Care Providers',
    '基因组创新': 'Genomic Innovation', '住宅建筑': 'Home Construction',
    '零售': 'Retail', '休闲娱乐': 'Leisure & Entertainment',
    '食品饮料': 'Food & Beverages',
}
DIRECTION_EN = {'右上': 'Up-right', '右下': 'Down-right',
    '左上': 'Up-left', '左下': 'Down-left',
    '平行坐标轴或基本静止': 'Axis-aligned / nearly stationary',
    '历史不完整': 'Incomplete history'}
PATH_RULE_EN = {'尾长内实际发生过': 'Actual crossing within the selected tail',
    '尾长起点→末端': 'Tail start → end only'}


def tr(english: bool, en: str, zh: str) -> str:
    return en if english else zh


def etf_group(value, english: bool):
    return ETF_GROUP_EN.get(str(value), str(value)) if english else value


def etf_name(value, english: bool):
    return ETF_NAME_EN.get(str(value), str(value)) if english else value


def rrg_method(value: str, english: bool):
    if english:
        return {
            'SMA10_30_9': 'RRG approximation · SMA (10/30/9)',
            'EMA14_36_5': 'USERM legacy · EMA (14/36) + 5D',
        }.get(value, value)
    from .rrg import METHOD_LABELS
    return METHOD_LABELS.get(value, value)


def path_label(value: str, english: bool):
    if not english:
        return str(value)
    s = str(value)
    if s.startswith('持续 '):
        return 'Remains in ' + s[len('持续 '):].title()
    if s.startswith('返回 '):
        return 'Returns to ' + s[len('返回 '):].title()
    # Quadrant pairs and multi-hop paths are already recognizable in English.
    return ' → '.join(part.title() if part.isupper() else part for part in s.split(' → '))


def movement_label(value: str, english: bool):
    return DIRECTION_EN.get(str(value), str(value)) if english else value


def path_rule_label(value: str, english: bool):
    return PATH_RULE_EN.get(str(value), str(value)) if english else value


def etf_column_name(label: str) -> str:
    """Translate display-only table headers, including user-selected N-day periods."""
    mapping = {
        '方向': 'Theme', '分组': 'Group', '组内名次': 'Peer rank',
        '组内相对分位': 'Peer percentile', 'RRG象限': 'RRG quadrant',
        '象限': 'Quadrant', 'RRG X (近似)': 'RRG X (approx.)',
        'RRG Y (近似)': 'RRG Y (approx.)', '20日量比': '20D relative volume',
    }
    if label in mapping:
        return mapping[label]
    import re
    for pattern, ending in [
        (r'^(\d+)日收益$', 'D return'), (r'^(\d+)日超额$', 'D excess return'),
        (r'^(\d+)日组内超额$', 'D peer excess return'),
    ]:
        match = re.match(pattern, str(label))
        if match:
            return match.group(1) + ending
    return label
