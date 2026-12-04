# 任务：ipo-copilot 的 Step 0 环境与数据验证

你是协助我完成课程项目（MIT 15.071 Project 2）的编码助手。项目是"科技 IPO 尽调与上市后事件 copilot"，旗舰案例是 SpaceX（ticker SPCX，2026-06-12 上市，主要 180 天锁定期约在 2026-12-08 结束）。
本任务只做**环境搭建与数据可行性验证**，不要写 agent 逻辑，不要做超出范围的重构。

## 约束
- 不要把任何 API key 写进代码、日志或 git。密钥只从环境变量或 `.env` 读取，并确保 `.gitignore` 包含 `.env`、`data/filings/`。
- 访问 SEC 必须声明身份（环境变量 `EDGAR_IDENTITY`，格式 `Name email@mit.edu`），限速不超过每秒 5 次。
- 网络调用失败时不要无限重试；最多重试 1 次，然后记录失败原因并走备选方案。
- 不要修改 `verify_env.py` 的验证逻辑来"让它通过"。如果要修 bug（例如库 API 变化导致的调用错误），可以改，但要在最后汇报里说明改了什么、为什么。

## 步骤

1. **建项目结构**（若不存在）：
   ```
   ipo-copilot/
   ├── verify_env.py            # 已提供
   ├── config.yaml              # 先放 quiet_period_days: 25 的占位，待 V5 核对后更新
   ├── .env.example             # ANTHROPIC_API_KEY=, ANTHROPIC_MODEL=, FINNHUB_API_KEY=, EDGAR_IDENTITY=
   ├── .gitignore
   ├── data/filings/  data/sections/  data/extracted/  data/labels/
   ├── src/  eval/  docs/
   └── requirements.txt
   ```
2. **虚拟环境与依赖**：创建 `.venv`，安装并写入 `requirements.txt`：
   `edgartools finnhub-python yfinance pandas pydantic anthropic requests python-dotenv pyyaml streamlit`
3. **提醒我填 `.env`**：创建 `.env.example` 后，停下来告诉我需要填哪四个变量，等我确认已经填好再继续。不要自己编造 key。
4. **运行**：`python verify_env.py`，完整保存终端输出。
5. **失败处理**：对每个 FAIL 项：
   - 先读 `docs/verification_log.md` 里的详情，判断是**配置问题**（key/身份缺失）、**库 API 变化**还是**数据确实不可得**。
   - 配置问题：告诉我缺什么。
   - 库 API 变化：查该库的最新文档/源码，做最小修复后重跑该项。
   - 数据不可得：执行脚本里写的备选方案的**第一步**（例如 V2 失败则写一个直接调用 `data.sec.gov/submissions/` 的小脚本取 accession 并下载主文档，带 User-Agent、限速 ≤5/s），验证后记录结果。
6. **SPCX 专项核对**（重要）：
   - 打开 `docs/spcx_lockup_snippets.md`，把里面的锁定期条款**逐条整理成一张表**：日期/触发条件、释放股数上限、适用持有人群体、原文片段位置。
   - 重点核对：12/8 是否为 180 天锁定期结束日；释放股数（二手来源称最多约 7.976 亿股）；Musk 及内部人的 366 天锁定期；是否有基于价格的提前释放条款及是否被触发。
   - **以 424B4 原文为准**；与二手来源（新闻/博客）不一致的地方单独列出来，标注"一手 vs 二手"。
   - 写入 `docs/spcx_lockup_table.md`。
7. **S-1 章节切分**：对 `data/filings/sample_S1_*.md` 查看 V6 的缺失项。如果是标题写法不同导致正则没命中，请扩展 `SECTION_PATTERNS` 的正则，并在汇报里列出改动。
8. **汇总**：生成 `docs/step0_summary.md`，包含：
   - 每项（V1–V7、SPCX）的最终状态（PASS / FAIL / MANUAL）与证据；
   - 还需要我手动做的事（至少包括：V5 的静默期规则——查 3-5 个已上市样本的首次分析师覆盖日期；以及任何你无法自动完成的项）；
   - 对"是否可以进入 Step 2（样本池）"的判断与理由。

## 完成标准
- `docs/verification_log.md`、`docs/verification_results.json`、`docs/spcx_lockup_table.md`、`docs/step0_summary.md` 都已生成。
- V1–V4 和 SPCX 全部 PASS，或已有经验证的备选方案。
- 最终回复里用不超过 10 行告诉我：哪些通过、哪些失败、我下一步需要做什么。不要贴大段日志。

## 止损规则
- 如果 V2（EDGAR）和 SPCX 在尝试备选方案后仍失败，立即停止并告诉我，不要继续往后做。
- 如果某一步需要付费或新的账号，停下来问我。
