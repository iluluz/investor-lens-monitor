# 调研报告（2026-12-03）

> 各项详情与全部来源 URL 见分报告：`docs/research/R1_R5_data.md`、`R2_R3_investors.md`、`R4_R7_compute.md`、`R6_universe.md`；股票池 `data/universe.csv`。
> 标注：✔ 已核实（一手来源） / ◐ 第三方或部分核实 / ✱ 推测。

## 0. 摘要

- **🔴 阻塞（新发现）：** 用 Claude 输出训练学生模型违反 Anthropic Usage Policy（明文禁止 "model distillation"，需事先授权，无学术豁免）。**锁定决策 #1 的老师→学生路线必须调整**，见第 9 节，推荐路线 C。
- **R1：** 核能用 EIA API v2；芯片用 SEC EDGAR（SIA、TrendForce 均禁止抓取）；金融用 Treasury 日度收益率（FRED 条款禁止入库和 ML 用途）。铀价没有合规的免费日频源，用 ETF 价格代理。
- **R2：** 第 4 位选 **Terry Smith**（语料充足，13F 可用）；备选 James Anderson（视角差异最大，但 13F 无法用于验证）。Hohn 淘汰。
- **R3：** Buffett/Smith 高可行；Munger 中高；段永平中（雪球禁止爬虫，只能人工整理，工作量大）。原文绝不入公开仓库。
- **R4：** Qwen3-8B（Apache-2.0）+ Unsloth QLoRA；GPU 用 MIT ORCD Engaging（免费，Kerberos 登录即开户），备选 Kaggle T4。老师成本按 Batch + 缓存：Sonnet 5.5 约 $17，Haiku 5.5 约 $1。
- **R5：** 行情主源 Tiingo、备源 yfinance；新闻用 Finnhub；公告用 EDGAR JSON。GitHub Actions 设双触发 + 手动补跑。
- **R6：** 48 只股票（3×16）。13F 重合：Fundsmith 6（三个行业都有）、Berkshire 5（全是金融）、段永平 3、TCI 3、Baillie Gifford 21（覆盖面广，不代表重仓）。
- **R7：** 复用 ai-hedge-fund（MIT）的 prompt 结构，须保留版权声明；TradingAgents、FinRobot、FinGPT 作引用。
- **R8：** Finnhub/Tiingo 限个人使用 → 仓库设为私有，demo 只展示评分和链接，不展示原始数据。
- **需要用户决策：** ① 路线 A/B/C；② 第 4 位确认 Smith；③ 今天申请 Tiingo、Finnhub、EIA 三个 key 和 MIT Engaging 账号；④ 为 API key 设消费上限（建议 $50）。

## R1 三个网站（用户未能确认原三站，以下为推荐）

| 行业 | 推荐 | API / key | 收盘后可得 | 条款 | 结论 |
|---|---|---|---|---|---|
| 核能/新能源 | EIA Open Data API v2（含 nuclear-outages，每日来自 NRC） | 官方 API，免费 key | 是（日更） | 公共数据 | 采用 ✔ |
| 芯片 | SEC EDGAR `data.sec.gov` submissions JSON | 免 key；UA 须带联系邮箱，≤10 次/秒 | 是 | 公平访问规则 | 采用 ✔ |
| 金融 | U.S. Treasury 日度收益率曲线 XML | 免 key | 是 | 公共数据 | 采用 ✔ |
| 不采用 | SIA（Cloudflare 403，robots 禁止 AI）、TrendForce（条款禁爬虫）、FRED（条款禁止入库与 ML/LLM 使用）、UxC/Cameco 铀价（需登录或仅月度） | — | — | 有风险 | 不建议抓取 ✔ |

SIA 月度销售数据可每月人工录入一次；铀价用 URA、SPUT、CCJ 价格代理。

## R2 第 4 位投资人

| | Terry Smith ★ | James Anderson（备选） | Chris Hohn |
|---|---|---|---|
| 语料 | 16 封年度信（每封约 6k 词），200–300 片段 ✔ | 约 100–150 片段，多为 2022 年前 BG 材料 ◐ | <100 片段 ✗ |
| 13F | CIK 1569205，2026-11-16，42 只，$12.9B ✔ | Lingotto CIK 1732768 主要是其他策略，Anderson 风格仅约 15–20% ✔ | CIK 1647251，约 10 只 |
| 行业重合 | 芯片 TSM/TXN、金融 V/MA、新能源 GEV | 弱 | 仅金融 |
| 与已选三位差异 | 中：不碰银行/周期/大宗、重 ROCE、怀疑 AI 资本开支 | 最大（成长/异常值） | 中 |
| 风险 | 与 Buffett 相近；2026 年换手率达到 51.8%；只计 Smith 署名的信；13F 中可能混有 Smithson 小盘股（✱，按 ≥1% 仓位过滤） | 13F 验证基本无效 | 语料不达标 |

按决策规则（≥100 片段且视角可区分）：Smith 通过，主选；Anderson 勉强通过，作备选。

## R3 语料清单（摘要；逐来源表见分报告）

| 投资人 | 主要来源 | 可行性 | 限制 |
|---|---|---|---|
| Buffett | berkshirehathaway.com 股东信 1977–2024（48 封） | 高 ✔ | 2025 年信由 Abel 执笔，必须排除；CNBC Buffett Archive 条款未找到 → 只人工阅读 |
| Munger | Wesco 10-K（1994–2011，EDGAR）、Berkshire 材料、Daily Journal 会议实录 | 中高 ◐ | 排除《Poor Charlie's Almanack》 |
| 段永平 | 浙大演讲（2025-01-05）、2025-11 访谈等媒体实录；《大道》中的极短摘录 | 中，全人工 ◐ | 雪球条款与 robots 禁止爬虫和 AI 使用；书籍摘录只用于检索，不进训练集 |
| Smith | Fundsmith 年度信、Owner's Manual | 高 ✔ | Fundsmith 具体条款未核实 |

**语料政策：** 原文、PDF、片段库只在本地使用并写入 `.gitignore`；仓库只提交 URL、编号和转述；输出统一标注 "AI 模拟"（见 R8）。

## R4 算力与基座模型

- **GPU：** MIT ORCD Engaging（L40S/H200，免费 ✔；排队时间未知 → 今天提交测试作业）；备选 Kaggle T4×2（约 30 小时/周，单次 12 小时 ◐）；Modal 每月 $30 额度可用 A100 约 11 小时 ✔。SuperCloud 来不及开通。
- **基座：** Qwen3-8B（Apache-2.0，可公开发布 adapter，中英文强）；备选 Ministral-3-8B（Apache-2.0）。Qwen3.5-9B 不适合 T4 上的 QLoRA。
- **配置（推算 ✱）：** Unsloth，r=16，lr 2e-4，2 epoch，序列长度 2048，有效 batch 16。T4 每 epoch 约 3.5–5 小时（需 checkpoint 续训）；L40S/A100 约 1–2 小时。每日推理 180 条，vLLM 约 5–15 分钟。
- **老师成本**（2,700 次 × 6k 输入 / 600 输出；价格 ✔）：

| 模型 | 标准 | Batch | Batch + 缓存 |
|---|---|---|---|
| Sonnet 5.5（$2/$10 每百万 token） | $48.6 | $24.3 | ≈$17 |
| Haiku 5.5（$0.10/$0.50 每百万 token） | $2.4 | $1.2 | ≈$0.85 |

thinking token 按输出计费 → 标注时设 effort=low。总预算建议 $40–60（含重跑）。Batch 最长 24 小时出结果。

## R5 数据 API 与自动化

- **行情：** 主源 Tiingo（免费：50 次/小时、1,000 次/天，30 年以上历史）；备源 yfinance（非官方接口，2025 年多次 429，Yahoo 条款禁止自动化抓取）。Alpha Vantage 每天 25 次，不够用；Stooq 从 2026-03 起要 key。
- **新闻：** Finnhub company-news（60 次/分钟 ✔；"1 年历史、仅北美公司" ◐ 需用 key 实测）。
- **公告：** `data.sec.gov` JSON；不要用 `/cgi-bin` RSS（robots 禁止）。
- **GitHub Actions：** 2026-03 起支持 `timezone: America/New_York` ✔（夏令时行为未写明）；高负载时会延迟或丢弃任务 ✔。方案：17:35 和 19:35 ET 两个触发 + `workflow_dispatch` + `concurrency` + 幂等写入 + 交易日历检查 + 每次回拉最近 5 天；parquet 和报告提交回仓库，`.duckdb` 运行时重建。
- **周五最小上线：** 先手动跑通一次 → 再开定时；准备手动补跑。

## R6 股票池

`data/universe.csv`：48 只股票（核能/新能源 16、芯片 16、金融 16），持仓数据为 Q3 2026 13F（来源 13f.info，与 dataroma 交叉核对一致）。注意：NEE 收购 Dominion 尚未完成；OKLO/SMR 年内下跌约 60% 以上；LEU 市值各来源不一致；约 38 只未逐一核实上市状态（✱）。

## R7 先例复用与许可

| 项目 | 许可 | 复用 | README 引用 |
|---|---|---|---|
| virattt/ai-hedge-fund | MIT | 投资人 agent prompt 结构、`Signal(value, reasoning)` 接口；无段永平 agent，需自建 | 保留 "Copyright (c) 2024 Virat Singh" |
| TradingAgents | Apache-2.0 | 只借鉴多 agent 思路 | arXiv:2412.20138 |
| FinRobot | Apache-2.0 | 只借鉴思路 | arXiv:2405.14767 |
| FinGPT | MIT | 金融 LoRA 相关工作 | arXiv:2306.06031 |

## R8 合规与条款

- **Anthropic：** Usage Policy（生效日 2026-11-12）"Do Not Abuse Our Platform" 一节禁止 "Use outputs to train an AI model (e.g., … "model distillation") without prior authorization"，适用于 API 用户 ✔；Commercial Terms D.4 禁止训练 competing models，并通过 D.2 引入 Usage Policy ✔。无学术豁免；不发布权重也不能免责。
- **数据：** Finnhub/Tiingo 限个人使用，Finnhub 禁止分享衍生结果，Tiingo 禁止向他人展示原始数据 → 仓库设为私有，demo 只展示评分和链接。EDGAR：UA 带联系邮箱，≤10 次/秒。FRED：不使用。
- **免责声明：**
  - 中文：本页面中的"投资人视角"为 AI 模拟，仅依据相关人物公开发表的投资原则进行推演，并非其本人观点，未经其本人或所属机构审阅、授权或认可。评分与理由可能存在错误或过时信息，13F 持仓仅用于事后对照验证。本内容仅用于 MIT 15.071 课程学习与研究，不构成任何投资建议或买卖证券的要约。
  - English: The "investor perspectives" shown here are AI simulations inspired by principles these individuals have stated publicly; they are not the views of those individuals and have not been reviewed, authorized, or endorsed by them or their firms. Scores and rationales may be wrong or out of date, and 13F holdings are used only for after-the-fact validation. This is an MIT 15.071 course project for educational purposes only and does not constitute investment advice or an offer to buy or sell any security.
- **仓库卫生：** 不得提交 `.env`/key、投资人原文/PDF/片段库、老师标注数据和训练集、Finnhub/Tiingo 原始数据、`.duckdb`。

## 9. 整体技术路线可行性判断

| 模块 | 判断 | 说明 |
|---|---|---|
| 每日数据管道 + DuckDB + 日报 | ✅ 可行 | 前提是今天拿到 key；周五可上线 |
| 投资人视角打分（Claude 直接打分 + RAG 原则片段） | ✅ 可行 | Haiku 5.5 每天 180 次调用仅需几美分 |
| RAG/SQL chatbot | ✅ 可行 | 常规做法 |
| **Claude 老师 → 开源学生蒸馏** | ❌ 按原样不可行 | Usage Policy 禁止，且 12/8 前无法获得授权 |
| 开源大模型老师 → Qwen3-8B 学生 | ⚠️ 可行但紧 | 老师许可须允许蒸馏（如 Qwen 系 Apache-2.0、DeepSeek MIT ✱，需核实具体型号）；还需免费或低价推理渠道和 GPU 排队，时间风险大 |
| 13F 验证 | ⚠️ 弱信号 | 重合样本少（每位投资人 3–6 只），只能作定性展示 |
| 段永平语料 | ⚠️ 人工量大 | 先做 50–100 个片段，不够再补 |

**推荐路线 C（先稳后进）：**
1. **主线（周五上线）：** Claude 直接按 4 位投资人视角打分 + 排名 + 日报 + chatbot。这正是评分重点（agentic workflow），且合规。
2. **加分项（12/5–12/7）：** 用许可允许蒸馏的开源大模型作老师，蒸馏到 Qwen3-8B LoRA；Claude 只作独立裁判（评估一致性和事实性），不产生训练数据。来不及就在 deck 中写成 "future work"，并说明为什么没用 Claude 蒸馏（这本身是对评估诚实性的加分点）。
3. README/deck 需改写原表述："学生是老师行为的压缩版" 中的老师改为开源模型。

## 附录：未核实项（汇总）

- 开源老师模型的具体型号、许可是否明确允许蒸馏、免费推理渠道（路线 A 前必须核实）。
- Engaging 排队时间和单人 GPU 上限；Kaggle 配额（第三方来源）。
- Finnhub 免费版新闻历史深度；GitHub Actions 夏令时行为。
- CNBC Buffett Archive 与 Fundsmith 条款；Fundsmith 13F 中 Smithson 持仓占比。
- universe 中约 38 只股票的上市状态；LEU 市值。
- 各分报告末尾 "未核实项" 共约 30 条。
