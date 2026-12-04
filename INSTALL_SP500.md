# USERM V2.0 · S&P500 股票轮动扩展 — 安装与运行

**数据源：** Yahoo Finance（唯一行情与市值数据来源）；标普500**成分名单**来自公开维基百科转录的 GitHub CSV（不提供价格）。

**ETF原逻辑不变：** `userm/rrg.py`、`userm/signals.py`、`userm/data.py`、`scripts/refresh_public.py` 与原有 ETF 定时工作流均**不需要替换**。

## 你收到的是什么？

这是针对 `https://github.com/Buran1207/USERM` 当前 `main` 的**增量安装包**，不包含旧行情文件，不覆盖 `data/etf_prices.csv.gz`、`data/spy_prices.csv.gz`。

```text
app.py                              # 仅新增 ETF/S&P500 模式切换
userm/stock_rotation.py             # 复用原 peer-relative 与 SPY RRG 计算
userm/stock_app.py                  # 500+点多模式地图/市值行业筛选/轨迹与表格
scripts/refresh_stocks.py           # Yahoo单源批量历史+增量更新、市值快照
.github/workflows/update-stocks.yml # 独立股票定时任务
requirements.txt                    # Streamlit依赖
requirements-update.txt             # 更新依赖（含 yfinance[repair]）
tests/test_sp500.py                 # 模拟行情/复权/筛选/全链路测试
INSTALL_SP500.md                    # 此说明
INSTALL_TO_USERM.ps1                # 安全复制脚本（需本机已有 Git clone）
data/stocks/README.md               # 股票数据目录说明（bootstrap后生成实数据）
```

## 一次性部署（推荐：GitHub Desktop 或 PowerShell+Git，不要在GitHub网页版手动逐行粘贴）

1. 安装 Git，确保能通过有仓库写权限的 GitHub 账号推送。备份本地现有用户改动。
2. 将本ZIP解压至任意目录，例如 `C:\code\USERM_V2_PACKAGE`；注意显示隐藏文件夹 `.github`。
3. 打开 **PowerShell**，在解压目录运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\INSTALL_TO_USERM.ps1 -Repo "C:\code\USERM"
```

该脚本**只复制**新文件，并打印 `git status`，**不会**自动提交或改写你的仓库。如果你原本的 `C:\code\USERM` 只是一个解压目录、不是Git工作树，先使用 GitHub Desktop 或：

```powershell
cd C:\code
# 改用一个不存在的目录，以免覆盖旧目录
git clone https://github.com/Buran1207/USERM.git USERM_V2_DEPLOY
cd C:\code\USERM_V2_PACKAGE
powershell -ExecutionPolicy Bypass -File .\INSTALL_TO_USERM.ps1 -Repo "C:\code\USERM_V2_DEPLOY"
```

4. 确认 `git status` 变更范围正确，然后在 repo 路径提交：

```powershell
cd C:\code\USERM_V2_DEPLOY  # 或你选择的实际Git目录
python -m pip install -r requirements-update.txt
python -m pip install pytest
python -m pytest -q tests/test_sp500.py
# 使用相应 GitHub 账号推送
git add app.py userm/stock_rotation.py userm/stock_app.py scripts/refresh_stocks.py .github/workflows/update-stocks.yml requirements.txt requirements-update.txt tests/test_sp500.py data/stocks/README.md
git commit -m "feat: S&P500 stock rotation alongside original ETF"
git push origin main
```

注意：若你的 Git 目录与示例不同，请改为真实路径。测试命令仅为静态/模拟测试，不从Yahoo实际下载；脚本未修改ETF文件。

## 首次运行

访问 `https://github.com/Buran1207/USERM/actions` → **USERM S&P500 stock EOD** → **Run workflow** → `main` → `mode=bootstrap` → Run。首次全量取数时间/成功比例取决于Yahoo接口限流和网络，**不保证第一轮全500只成功**；缺失股票记录在 `data/stocks/stock_manifest.json`，每日任务继续补齐。请等待 bootstrap GitHub 任务实际完成并确认提交，而不是把老ETF快照误当新个股数据。

从那以后 `mode=daily` 由独立 Actions 自动运行，**ETF Actions不变**。两个工作流都向同一个仓库提交各自的数据目录；使用普通推送、冲突重试，不使用强制推送。

注意 GitHub 定时任务可能丢弃/延迟，单靠免费GitHub Actions和Yahoo不能保证北京时间06:00之前100%更新；`stock_manifest.json`、Streamlit状态栏会如实显示数据落后或未覆盖的股票。

## 基准与信号精确定义

- RRG 的基准仍为SPY，调用**未修改**的 `userm.rrg.rrg_series`；默认 SMA10/30/9，可选EMA14/36+5。
- 组内相对收益使用**未修改**的 `userm.signals._one_etf` 技术计算机制，每只股票对其所在**全行业其他股票**的等权每日回报（不含自己），最低3个有效同业。个股所属行业来自GICS。
- `rotation_rank` 在**全行业**计算后才应用市值/行业/象限UI过滤，拖动市值范围**不会重写排名**。
- 按钮“全市场分布 / 重点高亮 / 个股轨迹”仅更改显示，不改变X、Y，尾长只影响轨迹显示。
- `volume` 仍采用Yahoo原始量，RRG使用前复权收盘价。缺失行情不可用，**不前向填充**。股票单个失败不会阻塞整个ETF更新；股票界面将其标为不可用。

## 市值数据注意

`fast_info['market_cap']`来自Yahoo。首次bootstrap尽量抓取全部；日常任务默认分批更新**125只**，记录真实 `date`/`retrieved_utc`；约4个交易日轮换一遍（如果接口成功），**不是保证所有股票市值每天更新**。缺市值的股票在市值筛选激活时不应误判为满足条件。历史研究日期仅使用不晚于该日的已采集市值快照，**不会用现在的市值冒充2020年的历史市值**。

当前S&P500名单来自最新公开成分列表；回看2020年的RRG，仅是“对当前成分的历史追溯”，**不是历史实时成分的PIT回测**。这是一项明确的数据能力限制，不是隐藏假设。

## 数据目录

```text
data/stocks/universe.csv                    # 本期现有成分/行业
data/stocks/universe_metadata.json          # 名单来源/抓取时间
data/stocks/stock_prices_2020.csv.gz        # 按年份分片，直到本年
data/stocks/stock_prices_2021.csv.gz
...
data/stocks/stock_prices_2026.csv.gz
data/stocks/market_caps.csv.gz              # 实际已抓取市值时间序列
data/stocks/market_cap_attempts.csv         # 轮换请求日期
data/stocks/stock_manifest.json             # 数据覆盖与缺失状态
```

为避免必须安装`pyarrow`和大Parquet仓库文件，本版采用**按年份分片的CSV.gz**；这是存储实现选择，不影响计算公式。GitHub历史会不断保存大二进制文件的版本，长期超过仓库存储建议规模时，需要另行迁移存储（当前未接入外部数据存储服务）。

## 数据授权

`USERM_DATA_AUTHORIZED=yes` 只是程序的**权利确认门禁**，不是许可证。需确保Yahoo数据商业用途/公开数据再分发权限符合你的实际使用场景；S&P500名单也须遵守各自来源条件。如许可不明确，应先验证用途再部署，不得因配置变量就认定已获授权。

## 质量验收

运行：`python -m pytest -q` （在含原版本测试文件的项目内）。本代码包发布前进行了**36项本地离线测试**，其中包括500个证券的模拟bootstrap和随后一日增量更新，**不代表已成功在GitHub实际抓到500只Yahoo行情**。上线验收请检查GitHub Actions日志、`data/stocks/stock_manifest.json` 里 `fresh_symbols/universe_count`、以及Streamlit页面。
