# USERM V2.1 — S&P500 Trajectory-First Map

## What changed

The first map is no longer a point cloud with a preselected stock list. Every available S&P500 security is processed, and the original RRG coordinates generate 5-trading-day trajectory patterns. The UI prioritizes candidates for visually inspecting complete paths, with arrows on the most recent segment.

**Map 1: 轨迹机会扫描**: historical tails for every eligible security are shown in light gray; auto-discovered trails are visible in colored strokes. Users do **not** choose stocks first. Pattern filters (four positive shapes by default) and highlight limits (10–50) control visibility, not scoring.

**Map 2: 行业轨迹矩阵**: 11 GICS sector panels, with all trails faint and three automatically highlighted per sector; expand a sector for a full-size map.

**Map 3: 全市场轨迹回放**: Plotly animation of all filtered securities' trails over the past 5/10/20 days. Auto-discovery is recomputed per frame with **only the frame date and previous data**. The share universe/market-cap filter is fixed at the chosen as-of research date, explicitly disclosed.

## No algorithm changes

- `userm.rrg.rrg_series` is unchanged. Default 10/30/9 SMA approximation and alternative 14/36 EMA + 5-day relation remain.
- `userm.signals._one_etf`, `latest_table` and all ETF-side original code remain unchanged.
- The benchmark is SPY for both ETF and S&P500 RRG.
- Descriptive `dx5`, `dy5`, `up_right_days`, and trajectory patterns are NOT a new factor score, position model, or forward-looking prediction.

## Key safeguards

No future information in trajectory classification. If any of the last six **market** sessions is missing for a security, it cannot qualify for a trajectory pattern. Gap bars are not forward-filled; lines break across missing days. Display-specific auto highlights cannot change the underlying RRG coordinates or industry rankings.

Source: Yahoo Finance via yfinance only for price and market cap. Current index constituents come from publicly available membership metadata, **not** a second market-data vendor. Historical constituent PIT / historical market-cap completeness remain unresolved and are labeled as limitations.

## Tests

`python -m pytest -q tests/test_sp500.py tests/test_trajectory.py` (requires the existing USERM repository).

For the full existing test suite, run `python -m pytest -q tests`.
