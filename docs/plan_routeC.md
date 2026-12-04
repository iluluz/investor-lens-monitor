# 路线 C 执行计划（12/4 周五 → 12/8 周二提交）

**原则：** 主线保证周五上线、周二可交付；加分项（RL、开源模型 LoRA）做不完就写进 future work。所有模型调用只做推理，不用 Claude 输出训练任何模型。

## 0. 分工：4 个完整工种（按职能拥有端到端产出，工作量不平均）

| 工种 | 端到端拥有 | 关键交付物 | 负荷 / 高峰 |
|---|---|---|---|
| **DE 数据工程师** | 数据从源头到 DuckDB 的一切：接入、回填、质量检查、调度、运维 | `src/ingest/`、`data/*.parquet`、`daily.yml`、数据字典 | 约 20%，**集中在周五**；之后转为运维 |
| **KE 知识工程师** | 从"原始语料"到"可检索的原则卡片"：来源采集与许可登记、Claude 提炼卡片、人工抽检、检索服务 `search_kb()` | `data/kb_sources.csv`、`data/kb/`（本地）、`src/kb/`、`docs/corpus_policy.md` | 约 25%；**周五晚到周六**高峰，之后补段永平卡片、调检索 |
| **ME 模型 / Agent 工程师**（建议由用 Hermes 的队友担任） | 从"卡片 + 数据"到"打分结果"：4 个打分 agent、历史批量打分、benchmark 运行、奖励驱动聚合、可选 LoRA | `src/agents/`、`src/rank/weights`、`scores` 表 | 约 30%，**最重**；周六、周日、周一持续 |
| **PE 产品工程师** | 用户看到的一切：排名聚合、日报生成、Streamlit 页面、chatbot | `src/report/`、`app/`、每日 HTML/MD 日报 | 约 25%；周日高峰，周一打磨 demo |
| ~~RE 研究、评估与交付负责人~~ | 暂不分配。评估与交付（README / deck / 视频）待定，见 D4、D5 | — | — |

**接口契约**（周五晚前定稿，各工种按契约并行，互不等待）：
1. DE → 全体：DuckDB 表结构（`prices`、`news`、`filings`、`macro`、`universe`）+ 数据字典。
2. KE → ME、PE：原则卡片 schema `{id, investor, principle, short_quote, source_url, year, applicable_metrics}` + 函数 `search_kb(investor, query, k) -> list[card]`。周五晚先交 20 张样例卡片，ME 用它联调。
3. ME → PE：打分 schema `Signal{ticker, date, investor, score, confidence, reasoning, cited_card_ids, cited_data_fields}`，写入 `scores` 表。
4. 每日 22:00（美东）15 分钟同步会。

**人员建议：** KE 需要懂中文（段永平语料）；欧洲队友适合 DE 或 PE。

**Hermes Agent 的定位（ME 使用）：**
- 作为开发和批处理工具（MIT 许可，可接 Anthropic、OpenRouter、Ollama、vLLM）。
- 生产管道仍用我们自己的确定性脚本：Hermes 的自我改进记忆会让行为不可复现。
- 可选：用它内置的 cron 作为 GitHub Actions 的备用调度。
- 加分项 LoRA 的开源老师：Hermes-4-14B（Apache-2.0，Qwen3 底座）。

## 1. 缝合地图（复用什么，自己做什么）

| 来源（许可） | 拿什么 | 怎么改 | 必须做 |
|---|---|---|---|
| virattt/ai-hedge-fund（MIT） | 投资人 agent 写法（指标分析函数 + persona prompt）、`Signal(signal, confidence, reasoning)` schema、Buffett/Munger agent | 把它的数据接口（financialdatasets.ai，大多数 ticker 收费，需核实）换成读我们的 DuckDB；prompt 注入 RAG 检索到的原则卡片；新增 段永平 / Terry Smith agent | 保留 LICENSE 与 "Copyright (c) 2024 Virat Singh"；README 引用 |
| 同上，原版 agent | **作为 benchmark**：同一批 (ticker, 日期) 跑原版 prompt-only agent | 不改，只换数据源 | 只推理 |
| TauricResearch/TradingAgents（Apache-2.0） | bull/bear 辩论思路：对排名前 5 加一步"反方质询" | 只借鉴思路，自己写；若复制代码须保留 NOTICE | README 引用 arXiv:2412.20138 |
| AI4Finance FinRobot（Apache-2.0） | 报告生成 / 链式分析的结构参考 | 只借鉴思路 | 引用 arXiv:2405.14767 |
| AI4Finance FinGPT（MIT） | 可选 benchmark：新闻情绪 LoRA | 有 GPU 才做 | 引用 arXiv:2306.06031 |
| 自己做 | 数据管道、原则知识库、聚合排名、日报、chatbot、评估 | — | — |

## 2. 日程

### D1 周五 12/4 —— 数据上线（DE 主导；KE、ME、PE 并行准备）
1. DE：建私有 repo，导入 step0 骨架（`.gitignore` 已含 `.env`、`data/filings/`；补上 `.duckdb`、语料目录）。
2. DE：`src/ingest/` 五个 fetcher：Tiingo 行情、Finnhub 新闻、EDGAR submissions、EIA nuclear-outages、Treasury 收益率 → parquet → DuckDB。每个 fetcher 都要幂等，并回拉最近 5 天。
3. DE：回填历史：48 只股票 2 年日线、近 1 年新闻。
4. DE：`.github/workflows/daily.yml`：17:35 与 19:35 ET 两个触发 + `workflow_dispatch` + `concurrency` + 交易日检查；secrets 放 key 和 SEC UA。**先手动跑通一次。**
5. ME：fork ai-hedge-fund 的 agent 代码进 `src/agents/`，阅读并标出数据接口要替换的位置。
6. PE：Streamlit 页面骨架（排名表 + 个股页 + 免责声明）。
7. KE：建来源清单并登记许可；先交 20 张样例卡片 + `search_kb()` 桩函数。

### D2 周六 12/5 —— 知识库 + 打分 agent（KE、ME 主导）
1. KE：原则卡片库 `data/kb/`（本地，不提交原文）。每位投资人 100–200 张卡片：`{id, investor, principle, short_quote(≤2 句), source_url, year, applicable_metrics}`。由 Claude 从信件中提炼（只用于检索，合规），KE 人工抽检 10%。段永平：先人工整理 50–100 张。
2. KE：检索：先用 BM25 + 小型 embedding（本地 sentence-transformers），按 (投资人, 股票的行业/指标特征) 召回 top-k 卡片。
3. ME：4 个打分 agent = ai-hedge-fund 指标函数 + 检索卡片 + persona prompt。输出 pydantic schema：`score(-100..100), confidence, reasoning, cited_card_ids, cited_data_fields`。
4. ME：历史打分：2026-07 至 11 月每周快照 × 48 只 × 4 人 ≈ 4,200 次，走 Batch API（Haiku 约 $2；Sonnet 约 $40）。
5. ME：接上 benchmark：原版 ai-hedge-fund agent 在同一批日期上跑一遍（DE 提供数据适配）。

### D3 周日 12/6 —— 排名 + 日报 + chatbot（PE 主导）
1. PE：聚合：4 个视角分数 → 信号排名（先等权；再加"视角一致度"列）。
2. PE：日报生成：每条结论附证据（数据字段 / 新闻链接 / 卡片 id），并带免责声明。
3. PE：chatbot：Claude tool use，两个工具：`sql_query`（DuckDB，只读）和 `search_kb`（原则卡片）。
4. ME（可选）：对前 5 名加 TradingAgents 式的反方质询，产出"主要风险"一栏。
5. DE：日报接入每日 workflow；确认周五、周一两次真实运行都成功。

### D4 周一 12/7 —— 评估 + 加分项（评估负责人待定，ME 做加分项；收盘后产出第二份真实日报）
1. **评估**（全部写进 `eval/`）：
   - 视角区分度：4 人打分的相关矩阵、分歧最大的股票示例。
   - vs benchmark：与原版 ai-hedge-fund agent、简单动量 / 估值排名对比（排名相关性、前瞻收益）。
   - 13F 重合：定性展示（每人仅 3–6 只重合）。
   - 前瞻收益 IC（探索性）：**只用模型知识截止日之后的日期**，否则有前视偏差；需先查清所用 Claude 模型的训练截止日。
   - 日报事实性：抽 20 条结论人工核对；chatbot 测试 20 个问答。
2. **加分项 RL（轻量、诚实表述）：** 奖励函数 = 前瞻收益 / 13F 重合等规则信号，用它调整聚合权重（网格搜索或 bandit，walk-forward），不训练 LLM。deck 中写为 "reward-driven aggregation"；样本小，须说明过拟合风险。
3. **加分项 LoRA（时间允许才做）：** 开源大模型老师（许可须明确允许蒸馏，先核实）→ Qwen3-8B；否则写进 future work。

### D5 周二 12/8 —— 交付（负责人待定，全员）
1. README（一页）：架构图、复用与引用、免责声明、合规说明（为何不用 Claude 蒸馏）。
2. Deck 5–10 页：stakeholder 价值 → agentic workflow → 评估（诚实）→ 局限。
3. 2 分钟视频：日报 → 排名 → chatbot 问答一次。
4. 检查仓库卫生：无 key、无原文、无原始供应商数据。

## 3. 风险与止损

| 风险 | 止损 |
|---|---|
| 周五 GitHub Actions 不稳 | 手动跑 + 本地 cron；周一前保证有两份真实日报 |
| 段永平语料不够 | 50 张卡片也上线，在评估中注明 |
| 历史打分 Batch 延迟（最长 24 小时） | 周六中午前提交 |
| ai-hedge-fund 改造耗时 | 只取 prompt 和 schema，指标函数自己写 |
| 前视偏差 | 前瞻收益只作探索性结论，并注明 |
