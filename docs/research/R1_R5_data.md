# R1 / R5 / R8 数据源与自动化调研

> 调研日期：2026-12-03。所有结论都附 URL。标注规则：**[已核实]** = 本次直接打开官方页面或实际请求过；**[未核实]** = 只有第三方或二手来源；**[推断]** = 根据已核实事实推出的结论。置信度分 高/中/低。
> 本次调研没有登录、注册、绕过 robots.txt 或付费墙，请求中也没有带任何个人信息。

---

## R1 各板块数据网站评估

### 1. 核电/新能源

| 站点 | 结论 |
|---|---|
| **U.S. EIA Open Data API v2** | **采用（本板块首选）** |
| World Nuclear News (WNN) | 只作为人工阅读的新闻源；目前不建议自动抓取 |
| Cameco 铀价页 | 不建议抓取（条款禁止复制/再分发）；如需引用，每月手工记录一个数 |
| UxC | 不采用（需要登录/付费） |
| Numerco | 不采用（页面 404，未能确认） |
| TradingEconomics | 不建议抓取（商业数据商，条款未能确认） |

**U.S. EIA Open Data API v2**: https://www.eia.gov/opendata/
- 数据内容：电力、能源价格等；其中 "Nuclear plant generator outages" 标注为 "Pulled daily from NRC"，分 facility / generator / U.S. 三层，字段包括 capacity、outage、percent outage。[已核实，高] https://www.eia.gov/opendata/
- API 目录里没有铀价数据集。[已核实，中] 同上
- 官方 API：是。免费（"EIA data is provided free of charge"），但需要 API key（每次请求要带 `api_key=`）。不带 key 实测返回 `API_KEY_MISSING`。[已核实，高] https://www.eia.gov/opendata/documentation.php ；实测 `https://api.eia.gov/v2/nuclear-outages/`
- 限流：文档要求客户端自行限速（每秒、每小时），超限会临时停用 key，冷却后恢复；文档未给出具体数字。JSON 单次最多返回 5,000 行，XML 300 行，用 `offset`/`length` 分页。[已核实，高] https://www.eia.gov/opendata/documentation.php
- 条款：注册并遵守 API Terms of Service。[已核实，中] https://www.eia.gov/opendata/
- 更新频率：outage 数据每日更新。美股收盘当天是否能拿到当天数据：**不确定**（NRC 的日报通常反映当天早上的状态，推断最多晚 1 天）。[推断，中]
- 格式：JSON / XML。抓取难度 1/5。
- 前提：需要用团队邮箱在 https://www.eia.gov/opendata/register.php 申请 key。**本次调研没有注册。**

**World Nuclear News**: https://www.world-nuclear-news.org/
- 内容：全球核电行业新闻，首页约 18 条，最新一条日期是 2026-12-03。[已核实，高]
- RSS：首页上 "Follow our RSS" 链接到 `https://world-nuclear-news.org/?rss=feed`，但实测该地址返回的是 `text/html` 首页，不是 RSS/XML。[已核实，高；实测]
- robots.txt：`/robots.txt` 返回 404，即没有 robots 限制。[已核实，中]
- 条款：页面只有版权声明 "© 2007-2026 World Nuclear Association" 和隐私/Cookie 链接，没有找到使用条款。[已核实，中]
- 抓取难度 2/5（服务端渲染 HTML）。但它没有授权说明，而且 RSS 是坏的。
- 建议：现阶段不建议自动抓取。核电公司新闻改用 Finnhub company-news（见 R5）；WNN 只作为人工参考链接。

**Cameco 铀价**: https://www.cameco.com/invest/markets/uranium-price
- 内容：月度 spot 和 long-term 铀价，由 UxC 和 TradeTech 的月末价格计算平均，序列从 1988 到 2026-11，HTML 表格。[已核实，高]
- 更新：月度。日频监控用不上。
- robots.txt：没有禁止 `/invest/markets`。[已核实，高] https://www.cameco.com/robots.txt
- 条款：只授予 "personal, non-commercial use only" 的查看/打印许可，且 "copying, redistribution, use or publication … is prohibited"。[已核实，高] https://www.cameco.com/terms-of-use
- 难度 2/5。建议：**不建议抓取**。报告里只在每月手工引用一个数，并注明来源。

**UxC**: https://www.uxc.com/p/price
- 公开站只有每周 Ux U3O8 价格，最多延迟 72 小时，**需要免费账户**；日频价格只对付费订阅开放。[已核实，高]
- 结论：不采用（需要登录，违反本项目规则）。

**Numerco**: 原价格页 https://www.numerco.com/NSL/c-NSLprices.html 返回 404。不确定是否还有公开价格页。[已核实 404，高；其余未找到]

**TradingEconomics（铀价）**: robots.txt 只有 Sitemap 一行，没有 Disallow。[已核实，中] https://tradingeconomics.com/robots.txt
- 条款页 https://tradingeconomics.com/terms 返回 "Page Not Found"，没能读到条款。[已核实，中]
- 它是付费数据商（有付费 API）。[推断，中] 建议：**不建议抓取**。

**铀价替代方案**: 没有找到免费、有官方 API、且允许自动获取的日频铀现货价。务实做法是用铀相关 ETF 或个股价格（如 URA、SRUUF/SPUT、CCJ）作为代理变量，通过价格 API 获取。[推断，中]

### 2. 芯片

| 站点 | 结论 |
|---|---|
| SIA 月度销售 | 不建议抓取（Cloudflare 拦截，robots.txt 禁止 AI agent）；每月手工录入一个数 |
| TrendForce | 不建议抓取（条款明确禁止爬虫） |
| 公司 IR 页面 | 不建议逐站抓取；用 **SEC EDGAR**（8-K / 10-Q / 10-K）替代 |
| **SEC EDGAR（作用于芯片股）** | **采用（本板块首选）** |

**SIA (Semiconductor Industry Association)**: https://www.semiconductors.org/news/
- 内容：月度全球半导体销售（WSTS 口径的 3 个月移动平均）。例如 2026-11-03 发布的是 2026 年 9 月数据（$172.6B），滞后约 5 周。[未核实，中，来自搜索摘要] https://www.semiconductors.org/global-semiconductor-sales-increase-24-1-from-q2-2026-to-q3-2026/
- 官方 API：没有。
- robots.txt：`Content-Signal: search=yes,ai-train=no,use=reference`，并对约 40 个训练爬虫和 Claude-User、ChatGPT-User 等 AI agent 设了 `Disallow: /`。[已核实，高] https://www.semiconductors.org/robots.txt
- 实测：`/category/press-releases/` 和 `/feed/` 都返回 403（Cloudflare "Attention Required"）。[已核实，高；实测]
- 难度 5/5。建议：**不建议抓取**。每月由人工把一个数录入 CSV（一年 12 次）。
- WSTS 官网：本次未检查。

**TrendForce**: https://www.trendforce.com/
- 内容：DRAM/NAND 合约价、晶圆代工市场份额等，大部分需要付费。
- robots.txt：禁止 `/api/`、`/search`、`/searchNews` 等。[已核实，高] https://www.trendforce.com/robots.txt
- 条款 §6.2：未经书面同意，禁止通过 "data mining programs, web crawlers, or similar data collection tools" 复制、展示或分发内容。[已核实，高] https://www.trendforce.com/about/terms
- 建议：**不建议抓取**。

**公司 IR 页面**: 每家公司结构都不同，难度 3–4/5，也不稳定。[推断，中] 同样的信息（财报、8-K 新闻稿附件 EX-99.1）都可以从 SEC EDGAR 的官方 JSON 拿到。建议：用 EDGAR 替代。

**SEC EDGAR（芯片板块推荐）**: 见下面金融部分和 R5(c)。对芯片股，8-K（含业绩新闻稿）、10-Q、Form 4（内部人交易）都是最稳定、合规、当天可得的结构化信号。

### 3. 金融

| 站点 | 结论 |
|---|---|
| FRED API | 技术上最好用，但条款有风险（禁止缓存/入库，详见 R8）；需要团队确认后再用 |
| **U.S. Treasury Daily Yield Curve XML**（替代） | **采用（本板块首选，用于利率/曲线斜率信号）** |
| FDIC BankFind API | 可选采用（季度银行财务数据，不需要 key） |
| SEC EDGAR | 采用（所有板块的公告信号） |

**FRED API**: https://fred.stlouisfed.org/docs/api/fred/
- 需要 API key："All web service requests require an API key"。[已核实，高] https://fred.stlouisfed.org/docs/api/api_key.html
- 限流：API 文档页没有给出数字。条款写的是银行可设置/调整带宽上限。[已核实，中] https://fred.stlouisfed.org/legal/
- 条款要点 [已核实，高] https://fred.stlouisfed.org/legal/
  - 许可用于 "non-commercial, educational, and personal uses"。
  - 禁止 "Use the FRED® API in connection with storing, caching, or archiving any portion of the FRED® Services or FRED® Content … or incorporating any FRED® Content in any database, compilation, archive, cache"。
  - 禁止用于 "development or training of any software program or system or machine learning … large language models … generative artificial intelligence"。
  - 必须展示声明："This product uses the FRED® API but is not endorsed or certified by the Federal Reserve Bank of St. Louis."
  - 第三方版权序列（标注 Copyright 的，例如部分 ICE BofA 序列）需要另找数据所有者授权。
- 更新：日频序列（如 DGS10）一般在次日或当天晚些时候更新。具体时间未核实。
- 格式：JSON / XML。难度 1/5。
- **风险** [推断，中]：我们的设计是把数据写进 DuckDB，再接 RAG/LLM chatbot，这与"禁止入库/缓存"和"禁止用于 AI"两条直接冲突。

**U.S. Treasury Daily Treasury Par Yield Curve（替代 FRED 利率序列）**
- 页面：https://home.treasury.gov/treasury-daily-interest-rate-xml-feed
- 实测：`https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_yield_curve&field_tdr_date_value_month=202611` 返回 200 `application/xml`（Atom/OData 格式）。[已核实，高；实测]
- 不需要 key，难度 1/5。
- 条款：本次没有专门查 Treasury 的条款。美国联邦政府作品一般属于公有领域。[推断，中]
- 更新：每个交易日更新，通常在美东下午。具体时间未核实。[未核实，中]
- 作为金融板块首选的理由：官方、免费、无 key，可得到 2s10s、3m10y 曲线斜率，对银行股的净息差信号足够，而且没有 FRED 那样的入库禁令。

**FDIC BankFind Suite API**: https://api.fdic.gov/banks/docs （旧地址 banks.data.fdic.gov/docs 已 301 跳转到这里）
- 目前不需要 key："Users are currently not required to register and obtain a unique 'key'"。[已核实，高]
- 数据集：Institutions、Locations、History、Summary、Failures、SOD、Financial、Demographics。[已核实，高]
- 限流和更新频率：文档没有写。Call Report 财务数据是季度的。[推断，高]
- 建议：可选采用，作为银行股（尤其区域银行）的季度基本面补充；日频监控里用处不大。

**SEC EDGAR**: 见 R5(c)。

### R1 每个板块推荐一个

| 板块 | 推荐站点 | 理由 |
|---|---|---|
| 核电/新能源 | **U.S. EIA Open Data API v2**（nuclear-outages 等） | 官方 API，免费，日频；需要免费 key |
| 芯片 | **SEC EDGAR**（芯片公司的 8-K/10-Q/Form 4，data.sec.gov JSON） | 官方，无 key，延迟不到 1 秒；SIA/TrendForce 都不可抓 |
| 金融 | **U.S. Treasury Daily Yield Curve XML** | 官方，无 key，日频，没有 FRED 的入库/AI 条款冲突；FRED 等团队确认条款后再考虑 |

---

## R5 数据 API 与自动化

### (a) 价格

| 来源 | 免费额度 | 历史深度 | 稳定性/条款 | 结论 |
|---|---|---|---|---|
| **Tiingo** | 50 次/小时、1,000 次/天、500 个 symbol/月、1GB/月 [已核实，高] https://www.tiingo.com/about/pricing | 30 年以上日线 [已核实，高] | 官方 REST API，需要 key；仅限"internal use"：不得向他人展示或分享数据 [已核实，高] | **主源** |
| **yfinance** | 没有官方额度；Yahoo 会按 IP 限流 | 长（只要接口能用） | 非官方，抓的是 Yahoo 未公开的接口；2025 年多次出现 `YFRateLimitError`/429（crumb 失败），有用户 IP 被封超过 24 小时 [已核实，高] https://github.com/ranaroussi/yfinance/issues/2422 、https://github.com/ranaroussi/yfinance/issues/2297 、https://github.com/ranaroussi/yfinance/discussions/2431 ；有二手来源称 2026-01 `/v7/finance/quote` 返回 401 [未核实，低] https://docs.rs/crate/digdigdig3/0.2.3/source/src/l1/free/yahoo/README.md | **备源** |
| Finnhub | 60 次/分钟 [已核实，中] https://finnhub.io/pricing | 免费层不含 stock candles（日线历史属于 premium）[未核实，中] https://apicostcalc.com/finnhub.html | 个人使用许可 | 不作为价格源；只用来拿新闻和实时 quote |
| Alpha Vantage | 25 次/天 [已核实，高] https://www.alphavantage.co/support/ | `outputsize=full`（20 年以上）是 premium 功能，免费只有最近 100 个点 [已核实，高] https://www.alphavantage.co/documentation/ | 45 只票每天 25 次不够 | 不采用（页面写明"verified open-source or educational projects"可申请不限量，可以考虑申请，但本次没有申请） |
| Stooq | 每日配额，没有公开数字 | 长 | 2026-03 起下载需要 API key（通过 CAPTCHA 获取），pandas-datareader 已失效 [已核实 issue 存在，中] https://github.com/pydata/pandas-datareader/issues/1012 | 不采用 |
| FMP | 官网定价页返回 403，没能核实 | — | — | 未核实，不采用 |

**推荐** [推断，中高]：
- 主源 Tiingo：官方 API，稳定。约 45 只票，每天一次增量拉取用 45 次请求，在 50 次/小时以内（需要串行并 sleep 约 1–2 秒）。首次回填历史也只需 45 次。
- 备源 yfinance：用 `yf.download(tickers=[...])` 一次批量请求，减少 IP 限流概率。GitHub Actions 的共享云 IP 更容易被 Yahoo 限流 [推断，中]，所以只作为备源。
- 在 DuckDB 里记录每行数据的 `source` 字段，主源失败时自动切换。

### (b) 新闻

- **Finnhub `/company-news`**
  - 免费层 60 次/分钟。[已核实，中] https://finnhub.io/pricing
  - 超限返回 429；另有 30 次/秒的全局上限。[未核实，中，来自搜索摘要]
  - 只覆盖北美公司；免费层提供 1 年历史。[未核实，中] https://databar.ai/explore/finnhub-api/company-news-lookup 、https://nexusfi.com/d/data-providers/finnhub/ 。官方文档页由 JS 渲染，本次没能直接读到原文。
  - 新闻 WebSocket 是 Enterprise 功能。[未核实，中]
  - 结论：采用为主新闻源。45 只票每天 45 次请求，远低于限额。
- **SEC EDGAR（公告类"新闻"）**：8-K 新闻稿最可靠，见 (c)。
- **Tiingo News**：定价页写 "News API allows 3 Months of queryable history and all data going forward"。[已核实，中] https://www.tiingo.com/about/pricing 。免费 Starter 是否包含 News API **不确定**。
- **Alpha Vantage NEWS_SENTIMENT**：与价格共用每天 25 次额度。参数细节本次没读到（文档太长被截断）。[未核实]
- **Google News RSS**：只找到旧版条款，内容是"仅供个人非商业使用"；当前条款以及对自动轮询的态度**不确定**。[未核实，低] https://www.google.com/intl/en_us/terms_google_news.html 。建议不作为主源。

### (c) 公告/文件（SEC EDGAR）

- Fair access：上限 "10 requests/second"；必须在请求头里声明 User-Agent（格式示例 "Sample Company Name AdminContact@<domain>.com"）；建议带 `Accept-Encoding: gzip, deflate`。[已核实，高] https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data
- Submissions JSON：`https://data.sec.gov/submissions/CIK##########.json`（10 位，前补零）。不需要认证或 key。处理延迟 "typical … less than a second"。`submissions.zip` / `companyfacts.zip` 每晚约 3:00 a.m. ET 重新生成。[已核实，高] https://www.sec.gov/search-filings/edgar-application-programming-interfaces ；实测 CIK0000320193 返回 200 JSON。
- RSS：最新文件 feed 是 `/cgi-bin/browse-edgar?action=getcurrent&...&output=atom`，可以按 CIK 和表单类型过滤。[已核实，高] https://www.sec.gov/about/rss-feeds 。**但 sec.gov/robots.txt 对 `User-agent: *` 设了 `Disallow: /cgi-bin`**；`/Archives/edgar/data` 明确允许。[已核实，高] https://www.sec.gov/robots.txt
- 建议：用 data.sec.gov 的 submissions JSON 拉取，不用 cgi-bin RSS。约 45 个 CIK，每次请求间隔 ≥0.2 秒。User-Agent 填团队名和团队/课程联系邮箱，存在 secret 里，不要写进代码。

### (d) GitHub Actions 定时工作流

- 默认按 UTC 运行；最短间隔 5 分钟；只在默认分支上运行。[已核实，高] https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- 高负载时会延迟，负载够高时 "some queued jobs may be dropped"。[已核实，高] 同上
- 整点（每小时开始）负载最高，建议避开第 0 分钟。[未核实，中，多个二手来源转述官方文档] https://cronuru.com/guides/github-actions-scheduled-workflows
- 社区报告：2026-07 有新账号的公开仓库，定时任务晚了 8–14 小时，并有整次丢失；把分钟从 `:00` 改到 `:07` 也没用，官方没有回应。[已核实帖子内容，中] https://github.com/orgs/community/discussions/201738
- **时区新功能**：2026-03 起 `schedule` 支持 IANA 时区，例如 `timezone: "America/New_York"`。[已核实，高] https://blog.github.com/changelog/2026-03-19-github-actions-late-march-2026-updates/ 、https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax 。changelog 没有写夏令时（DST）怎么处理。[已核实，中]
- 60 天停用：公开仓库在 "no repository activity has occurred in 60 days" 后会自动停用定时任务；文档没有说私有仓库。[已核实，高] https://docs.github.com/en/actions/how-tos/manage-workflow-runs/disable-and-enable-workflows 。工作流自己用 bot 提交的 commit 算不算 activity：**不确定**。
- 免费额度：公开仓库的标准 runner 免费；私有仓库在 GitHub Free 下每月含 $12 计算额度（按 Linux 2-core $0.006/分钟算约 2,000 分钟，这是计算值）。Artifact/Packages 存储 500MB。[已核实，高] https://docs.github.com/en/billing/concepts/product-billing/github-actions
- Artifact 默认保留 90 天。[已核实，高] https://docs.github.com/en/actions/how-tos/manage-workflow-runs/remove-workflow-artifacts
- Secrets：在 Settings > Secrets and variables > Actions 设置，或用 `gh secret set`；日志里自动打码；fork 触发的工作流拿不到 secrets；不能在 `if:` 里直接使用。[已核实，高] https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
- `concurrency` 可以保证同一组同一时间只跑一个。[已核实，高] https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax

**稳健模式** [推断，中高]：
1. 两个 cron：`35 17 * * 1-5` 和 `35 19 * * 1-5`，都配 `timezone: "America/New_York"`。如果 timezone 字段校验失败，就退回到 UTC 写法 `35 22 * * 1-5` + `35 0 * * 2-6`（EST = UTC-5，12/4 适用；2027-03-14 起 EDT 时整体早一小时，仍在收盘后）。
2. 再加 `workflow_dispatch`，用于手动补跑。
3. 设置 `concurrency: {group: daily-pipeline, cancel-in-progress: false}`。
4. 幂等：脚本开头查 `run_log` 表，当天交易日已经成功就直接退出；所有写入都用 upsert（按 ticker+date 主键）。
5. 交易日历：用 `pandas_market_calendars` 或 `exchange_calendars` 判断当天 NYSE 是否开市（库本身未核实）。非交易日退出。
6. 补漏：每次运行都拉最近 5 个交易日，而不是只拉当天，这样即使中间丢了一次也能自愈。
7. 监控：失败时让 job 失败（GitHub 默认会发邮件）；在报告里写"数据截至日期"，过期就显示警告。

### (e) 周五 12/4 晚上上线的最小方案

**数据源**（都不需要付费）：
- 价格：Tiingo（key 放在 `TIINGO_API_KEY`），失败时用 yfinance
- 新闻：Finnhub company-news（`FINNHUB_API_KEY`），每只票拉最近 3 天
- 公告：SEC submissions JSON（`SEC_USER_AGENT` secret）
- 宏观：Treasury yield XML（不需要 key）；EIA nuclear-outages（`EIA_API_KEY`），可在周五之后再加
- SIA/铀价：手工维护 `data/manual/*.csv`

**工作流骨架** `.github/workflows/daily.yml`（大纲）：
```yaml
name: daily-pipeline
on:
  schedule:
    - cron: "35 17 * * 1-5"
      timezone: "America/New_York"
    - cron: "35 19 * * 1-5"
      timezone: "America/New_York"
  workflow_dispatch:
    inputs: { date: { required: false } }
concurrency: { group: daily-pipeline, cancel-in-progress: false }
permissions: { contents: write }
jobs:
  run:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.11", cache: pip }
      - run: pip install -r requirements.txt
      - run: python -m pipeline.check_calendar   # 非交易日或已完成 -> exit 0 并设置 skip 输出
      - run: python -m pipeline.ingest           # prices/news/filings/macro, upsert
        env: { TIINGO_API_KEY: ${{ secrets.TIINGO_API_KEY }}, FINNHUB_API_KEY: ${{ secrets.FINNHUB_API_KEY }}, SEC_USER_AGENT: ${{ secrets.SEC_USER_AGENT }} }
      - run: python -m pipeline.score && python -m pipeline.report
      - run: |  # 提交小体积数据和报告
          git config user.name "github-actions[bot]"
          git config user.email "41898283+github-actions[bot]@users.noreply.github.com"
          git add data/parquet reports && git commit -m "data: $(date -u +%F)" || true
          git pull --rebase && git push
```

**DB 存储方案对比** [推断，中]：

| 方案 | 优点 | 缺点 |
|---|---|---|
| 提交 parquet（按日期分区）到仓库，DuckDB 每次从 parquet 重建 | 最简单；有版本历史；chatbot 和队友直接 `git pull` 就能用；45 只票一年才几 MB | 仓库会慢慢变大；不要直接提交 `.duckdb` 二进制文件（每次全量变化，会产生 diff 和合并冲突） |
| Actions artifact | 不污染仓库 | 默认 90 天过期；下载要用 API/token；私有仓库占 500MB 配额 |
| Release asset（`gh release upload --clobber`） | 文件可以覆盖、URL 固定；不进 git 历史 | 没有历史版本；需要额外步骤 |

**建议**：周五采用"parquet + 报告 commit 回仓库"，`.duckdb` 写进 `.gitignore`，运行时重建；数据量变大以后再改用 release asset。用 bot commit 也能在一定程度上避免 60 天停用（是否计为 activity 未核实）。

**上线 checklist**：申请 Tiingo、Finnhub、EIA 的 key（用团队邮箱，每个人不要用个人隐私信息）；在 GitHub 设置 secrets；`workflow_dispatch` 先手动跑通一次；确认 12/4 17:35 ET 自动触发。如果没触发，19:35 那次会兜底，最后还可以手动跑。

---

## R8-数据条款

| 来源 | 条款要点 | 对课堂 demo 的含义 |
|---|---|---|
| **Finnhub 免费层** | "All plan listed on Finnhub website is strictly for personal use unless explicitly stated otherwise"；商业实体不得使用个人计划；未经书面同意不得 "redistribute or share access to data or derived results"；条款没有提到学术用途。[已核实，高] https://finnhub.io/terms-of-service | 非商业课堂作业接近"个人使用" [推断，中]。但把基于 Finnhub 的"derived results"公开展示，严格来说也属于分享 [推断，中]。建议：仓库和 demo 设为私有或仅课堂可见；报告里只放标题+原文链接+我们自己的评分，不转载全文；如果要公开，先发邮件请求许可。 |
| **Yahoo / yfinance** | yfinance README："not affiliated, endorsed, or vetted by Yahoo"，"intended for personal use only"。[已核实，高] https://github.com/ranaroussi/yfinance 。Yahoo ToS §2(d)(ix) 禁止未经许可 "access or collect data … using any automated means"（robots、spiders、scrapers）；§2(e) 禁止用于商业目的。[已核实，高] https://legal.yahoo.com/us/en/yahoo/terms/otos/index.html | yfinance 本身就是自动化获取，**严格说与 Yahoo ToS 冲突**。所以只作为备源，并在文档里写明这个风险；不对外公开 Yahoo 原始数据。 |
| **Tiingo 免费** | "you may only use the data for your own personal use and you may not display or share the data with another person"。[已核实，高] https://www.tiingo.com/about/pricing | 3 人团队加课堂展示，严格说已经算"share"。建议展示时只给衍生信号/排名和图表，不导出原始价格表；在 limitations 里说明。 |
| **SEC EDGAR** | 公开数据，无 key；遵守 10 req/s 和 User-Agent 声明；robots 禁止 `/cgi-bin`。[已核实，高] 见 R5(c) | 合规风险最低。 |
| **FRED** | 只限非商业/教育/个人用途；**禁止缓存、存档、写入任何数据库**；禁止用于 ML/LLM/生成式 AI 的开发或训练；必须展示规定的声明。[已核实，高] https://fred.stlouisfed.org/legal/ | 和"DuckDB 入库 + RAG/LLM chatbot"的架构有冲突 → 改用 Treasury XML；如果坚持用 FRED，需要团队明确接受风险，或者联系 St. Louis Fed。 |
| **EIA** | 免费，注册并遵守 API ToS。[已核实，中] https://www.eia.gov/opendata/ | ToS 全文本次没有读到，见未核实项。 |
| Cameco / TrendForce / SIA | Cameco 禁止复制和再分发；TrendForce 禁止爬虫；SIA 的 robots 禁止 AI agent，且有 Cloudflare 拦截。[已核实，高] 见 R1 | 都不建议抓取。 |

---

## 未核实项

1. Finnhub company-news 免费层"1 年历史"和"仅北美公司"：只有第三方来源，Finnhub 官方文档是 JS 渲染，没能读到原文。拿到 key 后实测 `from=` 一年前的数据即可确认。
2. Finnhub 免费层是否包含日线 candles（第三方说不含）。
3. Tiingo 免费 Starter 是否包含 News API。
4. Alpha Vantage NEWS_SENTIMENT 的参数和上限（文档太长被截断）；教育项目不限量的申请流程。
5. FMP 免费额度（官网 403）。
6. Stooq 当前配额和 key 的获取方式（只有 GitHub issue 和第三方来源）。
7. yfinance 在 2026 年是否有新的接口失效（只有一个二手来源说 2026-01 `/v7` 出现 401）。
8. GitHub Actions `timezone` 字段的 DST 行为；私有仓库是否也有 60 天停用；bot commit 是否算 activity。
9. "整点延迟最严重"这条官方原文本次没有直接读到（多个二手来源转述）。
10. EIA API ToS 全文和具体限流数字；nuclear-outages 每天的具体更新时间。
11. Treasury yield XML 的使用条款和每日发布时间。
12. FDIC API 的限流和更新频率。
13. WNN 是否有可用的 RSS 地址（`?rss=feed` 实测返回 HTML）；WNN 的使用条款。
14. Numerco 和 TradingEconomics 的条款（页面 404）。
15. WSTS 官网是否有可下载的数据。
16. SIA 2026 年 10 月数据的发布日期（预计 12 月上旬）。
17. `pandas_market_calendars` / `exchange_calendars` 的 2026–2027 日历准确性（本次没有检查）。
