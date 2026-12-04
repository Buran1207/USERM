# S&P500 研究数据目录

此处不预填行情、不伪造市值。首次部署后在GitHub Actions运行
`USERM S&P500 stock EOD` -> `Run workflow` -> `bootstrap`。

历史行情来自Yahoo Finance，分年度CSV.gz存储。S&P500当前成分及GICS分组来自公开Wikipedia转录CSV；并非严格的历史成员样本。

与`data/etf_prices.csv.gz`及`data/spy_prices.csv.gz`独立，ETF自动更新不受影响。
