# USERM V2.1 — S&P500 轨迹优先地图 · 安装说明（Windows）

> **给非程序员的最简步骤**：用 GitHub Desktop 下载你自己的仓库，把本 ZIP 解压后的内容合并进去，点击 **Commit to main → Push origin**；之后在 GitHub Actions 里执行一次 `bootstrap`。
>
> **如果你已经装过 V2.0**：不用删除原来的数据，也不用重新建立数据库；直接合并本包，提交、推送，刷新 Streamlit 即可。只有从未运行过 bootstrap 的仓库才需要首次建库。

**名称**：页面标签统一 `ETF` / `S&P500`。不会再出现 `S&P 500 个股` 的导航项。

## A. 电脑上的操作（不用敲代码）

1. 安装 [GitHub Desktop](https://desktop.github.com/)，登录 `Buran1207`（或有 USERM 仓库写权限的账号）。
2. 如果还没在 GitHub Desktop 下载仓库：点击 **File → Clone repository → URL**，地址填 `https://github.com/Buran1207/USERM.git`，选一个**空的新路径**，点击 **Clone**。若以前已克隆，请选中 USERM，再点击 **Repository → Pull** 获取最新版。
3. 下载本 ZIP，右键 **全部解压**。在 Windows 文件资源管理器中，打开解压后的目录；你应当直接看到 `app.py`、`userm`、`scripts`、`.github` 等项目。如果 ZIP 解压后又多套了一层文件夹，进入那一层再复制。
4. **复制解压目录里面的全部文件和文件夹**，粘贴到 GitHub Desktop 所指向的 USERM 本地仓库根目录。提示“替换目标中的文件”请选择 **替换**；原有 `data/etf_prices.csv.gz` 和 `data/spy_prices.csv.gz` 不在本包里，所以不会被覆盖。`.github` 文件夹会自动合并，**不要单独上传 workflows 目录到仓库根目录**。
5. 回到 GitHub Desktop，左侧应出现修改：`app.py`、`userm/stock_app.py`、`userm/trajectory.py`、`userm/trajectory_charts.py` 等。左下角 Summary 填 `S&P500 trajectory-first maps`，点击 **Commit to main**；再点击 **Push origin**。
6. 进入 [USERM 仓库](https://github.com/Buran1207/USERM)，确认有 `userm/trajectory.py`、`userm/trajectory_charts.py` 等文件。

**注意**：只想安装地图升级、已经运行过 V2.0 股票数据的人，完成第6步就可以直接打开 [Streamlit](https://usrotation.streamlit.app/) 检查新地图。若没有最新数据，可以先在 Actions 执行 `daily`。

## B. 首次建库（仅第一次需要）

1. 打开 [USERM Actions](https://github.com/Buran1207/USERM/actions)。
2. 左侧选择 **USERM S&P500 EOD**。
3. 点击 **Run workflow**，选择 `main`，下拉 `mode` 选择 **bootstrap**，再点击绿色 **Run workflow**。
4. 当任务显示绿色成功时，检查 `data/stocks/stock_manifest.json` 中 `fresh_symbols` 和 `universe_count`，再刷新 Streamlit。**红叉要打开失败作业日志，不要盲目反复点击**。
5. 如果以前已经建过库，不要重复跑 `bootstrap`；选择 `daily` 补近期数据即可。定时触发也会使用 `daily`。

Yahoo 是唯一行情与市值供应商，但免费接口可能因限速、休市、延迟而暂时缺少个别证券。该系统会记录失败和缺口，不使用第二行情商，也不伪造行情。GitHub 免费计划的调度无法保证北京时间06:00前100%成功。

## C. 新版地图怎么用

左侧选择 **S&P500**，再在“轨迹地图模式”选择：

| 地图 | 默认看什么 | 下一步 |
|---|---|---|
| **轨迹机会扫描**（默认） | 在所有符合市值/行业要求的证券中，用原 RRG 坐标自动识别进入领先、弱转强、领先强化、改善推进等轨迹。以 **完整尾线和方向箭头** 展示，而不只是当前点。 | 无需预先选股票；通过线上的悬停和下方发现表选出研究对象 |
| **行业轨迹矩阵** | 11大GICS行业分开的真实尾线，每行业高亮自动发现的3条推进型轨迹。 | 展开一个行业看完整地图，再查看详情 |
| **全市场轨迹回放** | 随历史日期变化的全部证券尾线；每一帧重新识别轨迹，而不是引用未来结果。 | 使用图下方日期滑块或 `▶ 播放` |

**底层公式完全不变**：默认 SPY-relative SMA(10/30/9)，可选择原 EMA(14/36)+5日公式，阈值仍为100；原ETF页面、行情和评分算法不变。

### 轨迹识别规则（描述，不是投资评分）

- **进入领先**：5日前 X<100，现在 X≥100、Y≥100。
- **弱转强启动**：5日前处于 Lagging，现在处于 Improving。
- **领先强化**：现在处于 Leading，且5日 ΔX>0、ΔY>0。
- **改善推进**：现在处于 Improving，且5日 ΔX>0。
- **领先转弱**：5日前处于 Leading，现在处于 Weakening。
- **弱势延续**：现在处于 Lagging，且5日 ΔX<0、ΔY<0。

轨迹展示顺序为 **形态优先级 → 最近5天同时向右上推进的天数 → 5日ΔX**，没有引入不透明综合分数。轨迹长度只决定画多少历史节点，不改变RRG公式。

### 数据口径

- `data/stocks/`：S&P500行情、市值、当前成分；`data/` 原ETF行情不改。
- `Yahoo Finance via yfinance`：唯一价格/市值数据源，前复权口径与上一版一致。
- 最新成分表来自公开名单，不是第二行情供应商。**回看历史仍是当前成分名单的历史价格，并非历史成分股无偏回测。**
- 历史市值只使用所选日期之前已归档的市值快照。没记录的旧日期不会使用今天的市值替代。
- RRG“向右上”表示**相对SPY**改善，不能直接当成股价上涨或自动买入信号。
- `USERM_DATA_AUTHORIZED=yes` 只是一道运行确认门禁，**不等于Yahoo商业使用或公开再分发授权**；请自行确认应用场景的许可。

## D. 包内文件

```text
app.py                              # ETF / S&P500 菜单入口
userm/stock_rotation.py             # 既有数据适配、排名与RRG对接
userm/stock_app.py                  # V2.1 Streamlit三类轨迹地图
userm/trajectory.py                 # NEW: 轨迹形态检测（只读原X/Y）
userm/trajectory_charts.py          # NEW: 完整尾线、行业矩阵、逐帧回放
scripts/refresh_stocks.py           # Yahoo单源、股票增量更新
.github/workflows/update-stocks.yml # S&P500独立GitHub Actions
requirements.txt
requirements-update.txt
tests/test_sp500.py
tests/test_trajectory.py           # NEW: 防前视、轨迹分类、可视化回归测试
data/stocks/README.md
INSTALL_TO_USERM.ps1              # 可选的脚本安装方式；不必使用
INSTALL_SP500.md
README_TRAJECTORY_V21.md
```

**不包含、不覆盖**：`userm/rrg.py`、`userm/signals.py`、`userm/data.py`、`userm/ui.py`、`scripts/refresh_public.py`、现有ETF数据和ETF更新工作流。

## E. 质量核验

本包在包含 USERM V1.5 既有模块的本地环境中，通过 **42项离线回归测试**，包括新增的轨迹历史防前视、缺失交易日、形态分类、矩阵以及动画帧。没有使用真实 Yahoo 网络去建立或验证全量500只证券数据库，也没有直接部署你线上 GitHub/Streamlit，不能据此保证现场更新必定成功。
