# USERM V2.2 — S&P500 轨迹手动筛选：最简单部署方法

**你的 GitHub 仓库已经有 V2.1 的 S&P500 页面，所以这次只需替换三个程序文件，不需要重新建库或上传行情。**

1. **下载并解压** `USERM_V22_SP500_Manual_Trajectory_Filters_PATCH_20261207.zip`。
2. 在 Windows **GitHub Desktop** 选择 `Buran1207/USERM`，先点 `Repository → Pull` 获取最新代码，再点 `Repository → Show in Explorer` 打开仓库所在文件夹。
3. 打开 ZIP 解压目录，复制**里面**的 `userm`、`tests` 文件夹及两份 `.md` 说明，粘贴到 GitHub 仓库根目录，出现重复文件时选 **替换目标中的文件**。这是**合并文件夹**，不应删除 `userm` 或 `tests` 原有的其他文件。
4. 回到 GitHub Desktop，查看文件变化，确认只有 `userm/stock_app.py`、`userm/trajectory.py`、`userm/trajectory_charts.py`、`tests/test_trajectory.py` 等；输入 Summary `S&P500 manual trajectory filters`，点击 `Commit to main`，再点击 `Push origin`。
5. 刷新 https://usrotation.streamlit.app/ → 选择 **S&P500**。地图只剩一张，左侧有历史路径、运动方向、末端象限、GICS行业、市值筛选；默认选中 Improving→Leading 和 Lagging→Improving。

**不需要**改 GitHub Actions、不需要重新执行 `bootstrap`、不需要删除 `data/stocks`、不需要安装第二数据源。只有新增仓库中本来就没建过S&P500数据，才需先按此前V2.0/V2.1说明建库。

如果 Streamlit 页面显示旧版，请先检查 GitHub `main` 分支对应三个 Python 文件的内容确实更新，并在Streamlit刷新页面；不要反复运行股票数据 Actions 来试图修改界面。

注意：本次代码已经通过离线回归测试，尚未在你的线上应用环境实际部署。详情见 `README_TRAJECTORY_V22.md`。
