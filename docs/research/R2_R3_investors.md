# R2 / R3 / R8 调研：第 4 位投资人选择 + 语料清单 + 免责声明

调研日期：2026-12-03。标注规则：**[V]** 已核实（本次直接读取一手来源，如 SEC EDGAR、官网 PDF），**[U]** 未核实（仅来自二手/聚合站/搜索摘要），**[I]** 推断；置信度 H/M/L。
13F 数据均由 SEC `data.sec.gov/submissions` 与各 filing 的 info table XML 直接解析（2026-12-03 抓取，正常 HTTP 请求，无登录）。

---

## R2 — 第 4 位投资人

### R2.1 13F 一手数据（Q3 2026，期末 2026-09-30）

| 机构 | CIK | 最新 13F-HR 提交日 | Accession | 持仓（去重发行人 / 行数） | 总市值 | 前 5 | 与三大板块的重合 | 标注 |
|---|---|---|---|---|---|---|---|---|
| Fundsmith LLP (Terry Smith) | 0001569205 | 2026-11-16 | 0001569205-26-000014 | 42 / 42 | $12.92B | WAT 7.7%, V 6.3%, MA 6.2%, VEEV 6.0%, SYK 5.7% | 芯片：TSM 4.1%, TXN 3.9%, RMBS, CRDO；金融：V, MA, MSCI, FICO（ADP 为边缘）；新能源/电力：NXT(Nextpower) 2.5%, GEV 1.3% | [V] H |
| TCI Fund Management (Chris Hohn) | 0001647251 | 2026-11-16 | 0001647251-26-000011 | 11 / 12 | $49.58B | GE 29.8%, V 22.0%, MCO 13.1%, SPGI 11.2%, GOOGL/GOOG 8.6% | 金融强（V, MCO, SPGI）；芯片 0；核能/新能源 0 | [V] H |
| Lingotto Investment Management LLP (含 Anderson 的 Innovation 策略) | 0001732768 | 2026-10-27 | 0001172661-26-004713 | 38 / 39 | $5.74B | SLB 13.1%, TEVA 12.1%, PSKY 10.5%, MOH 10.0%, CVNA 8.7% | 芯片：NVDA 3.0%, TSM 2.8%, SK Hynix；新能源：Fervo(地热) 0.2%；金融：Klarna 0.1% | [V] H |
| （参考）H&H International (段永平) | 0001759760 | 2026-11-16 | 0001759760-26-000008 | 16 / 16 | $17.19B | AAPL 41.1%, BRK 24.2%, PDD 12.7%, TSLA 8.4%, OXY 3.3% | 芯片：NVDA, CRDO, SNPS；金融：BRK | [V] H |
| （参考）Berkshire Hathaway | 0001067983 | 2026-11-16 | 0001193125-26-463399 | 27 / 89 | $304.20B | AAPL 25.0%, AXP 15.2%, GOOGL 12.0%, KO 11.3%, BAC 8.2% | 金融强；油气（CVX, OXY）非新能源；芯片 0 | [V] H |

链接：
- Fundsmith Q3 2026: https://www.sec.gov/Archives/edgar/data/1569205/000156920526000014/
- TCI Q3 2026: https://www.sec.gov/Archives/edgar/data/1647251/000164725126000011/
- Lingotto Q3 2026: https://www.sec.gov/Archives/edgar/data/1732768/000117266126004713/0001172661-26-004713-index.htm
- H&H Q3 2026: https://www.sec.gov/Archives/edgar/data/1759760/000175976026000008/
- Berkshire Q3 2026: https://www.sec.gov/Archives/edgar/data/1067983/000119312526463399/
- 提交记录 JSON: https://data.sec.gov/submissions/CIK0001569205.json （其余 CIK 同格式）

**关键发现（推翻部分初始假设）**
1. **Lingotto 13F 不是 Anderson 的组合** [V 数据 / I 归因, M]：前十大是 SLB、Teva、Paramount Skydance、Molina、Carvana、Range Resources、VEON、Mosaic——明显是价值/特殊事件风格（Lingotto/Exor 其他策略），Anderson 风格的名字（NVDA、TSM、Cloudflare、Moderna、Tempus AI、MercadoLibre、Aurora、Tesla、Joby、Nebius）合计约 15–20%。13F 不按策略拆分，用来做 Anderson 的验证会被严重污染。Innovation 策略本身规模约 $0.8–1.8B 且大量是私有公司（二手来源说法不一 [U] L：https://www.itiger.com/news/2537904378 ， https://www.lingotto.com/innovation-aboutus ）。
2. **Fundsmith 13F 也含 Smithson 等其他基金** [I, M]：0.1–0.2% 的小盘名字（Rambus、Napco、Badger Meter、Paycom 等）很可能来自 Smithson（Simon Barnard 管理，且其已宣布卸任：https://www.ii.co.uk/analysis-commentary/smithsons-barnard-step-down-fund-ii540282 [U]）。建议验证时只用权重 ≥1% 的约 24 只（≈ Fundsmith Equity Fund 核心），并可用 FEF 月度 factsheet 的 top 10 交叉核对。
3. 与 known facts 的对照：Berkshire Q3 2026 总值 $304.2B ✔，提交日 11/16 ✔；“30 holdings” 与我按发行人去重的 27 个不同（行数 89，差异来自计数口径：按股票类别/CUSIP 计可得约 30）——口径问题，非事实冲突。H&H Q1 2026 提交日 5/19 ✔（EDGAR）。Fundsmith CIK、TCI CIK ✔。TCI Q1 2026 “$45.2B / 10 holdings” 本次未复核；Q3 2026 为 11 发行人 / $49.6B。Lingotto 第 3 季度 filing 在 10-27 提交（早于 11/16 截止）。

### R2.2 候选人对比

| 维度 | James Anderson | Terry Smith | Chris Hohn |
|---|---|---|---|
| 现职 & 时间线 | Lingotto Innovation 的 Managing Partner & CIO（官网团队页 [V] H：https://www.lingotto.com/innovation/team ）；2000–2022 年任 Scottish Mortgage (共同)基金经理，2022-04-30 卸任（[U] M：https://morningstar.co.uk/uk/news/210608/scottish-mortgage-manager-to-retire.aspx ）；2023 加入 Lingotto（known fact，未复核） | Fundsmith 创始人/CIO，2010 年创立；2026 年股东大会上称 Julian Robins 为“第一顺位”继任者，但公司称其未考虑退休（[U] M：https://www.investmentweek.co.uk/news/4028070/terry-smith-names-julian-robins-potential-fundsmith-successor ）；2026 H1 换手率创纪录 51.8%，称“do nothing”第三条需修正（[U] M：https://global.morningstar.com/en-gb/funds/what-terry-smiths-latest-fundsmith-letter-means-investors ） | TCI 创始人，2003 年起；同时主导 CIFF 基金会（[U] M：https://en.wikipedia.org/wiki/Chris_Hohn ） |
| 一手公开语料 | Baillie Gifford / Scottish Mortgage 官网文章与 AGM 文字稿（例：2021 AGM 文字稿 PDF https://media.bailliegifford.com/mws/1m0csd2f/scottish-mortgage-agm-film-james-anderson-june-2021_transcript.pdf ；2022 Managers' Review https://www.scottishmortgage.com/en/uk/individual-investors/insights/ic-article/sm-articles-2022-managers-review-10000688 ）；Ritholtz Masters in Business 文字稿 2022（https://ritholtz.com/2022/02/transcript-james-anderson/ ）；2025 年后播客（Money Maze 文字稿需密码 https://www.moneymazepodcast.com/podcast/james-anderson ）；Lingotto 官网需声明“专业投资者”才能进入 → 不使用 | 16 封年度致股东信（2010–2025 年度，最新 2026-01，已核实为“sixteenth annual letter”，约 6,000 词/封 [V] H：https://www.fundsmith.co.uk/media/4hcfd1pg/2025-fef-annual-letter-web.pdf ）；半年度信（如 2026-07）；年度股东大会视频（官方 https://www.fundsmith.eu/tv ，官方文字稿未找到；第三方付费文字稿不可用）；Stewardship report；Smith 的书《Investing for Growth》（版权书，排除） | 少量访谈文字稿（Nicolai Tangen 播客，第三方转写 https://librariancapital.substack.com/p/chris-hohn-interview-by-nicolai-tangen ；2025 Christian Sinding 访谈 https://aletteraday.substack.com/p/letter-280-chris-hohn-and-christian ）；激进主义公开信（个别公司）；无公开年度信（[U] M） |
| 估计可得片段数 | 约 20–40 篇文章/文字稿 → 100–150 短片段可行但需人工逐篇筛选，且多数为 2022 年前（BG 团队语境）[I] M | ≥16 封年信 × 约 6k 词 ≈ 10 万词 → 200–300 片段轻松 [I] H | 约 5–15 篇 → 很难到 100，且大量是气候/激进主义话题 [I] M |
| 版权/使用条款 | Baillie Gifford：内容版权归 BG，未经同意不得复制到其他出版物（[U] M：https://www.bailliegifford.com/pages/terms-of-use/ ）；Lingotto 站点有入站条款 → 不抓 | Fundsmith：版权保护，禁止未经书面同意用于公开/商业用途（.eu / .com 法律声明 [U] M：https://www.fundsmith.eu/legal-notice ， https://www.fundsmith.com/legal-notice ）；fundsmith.co.uk 对自动请求返回 403 → 手动下载 PDF | 第三方转写稿版权归转写者/平台；短引用、仅本地 |
| 13F 验证可用性 | 差：Lingotto 13F 混合多策略，Innovation 只占小部分且多为私有公司；SMT 持仓 2022 年后非其决策 | 好：Fundsmith LLP 13F 干净度较高（需剔除 Smithson 小仓位） | 好但样本极小：11 只，集中于 GE/V/MCO/SPGI |
| 与三大板块重合 | 芯片强、新能源中（Fervo、Tesla），金融弱 | 芯片中（TSM、TXN）、金融强（V、MA、MSCI、FICO）、电力/新能源弱-中（GEV、Nextpower） | 金融强，芯片/能源零 |
| 视角区分度（相对 Buffett/Munger/段永平） | **高**：极端赢家/“少数公司贡献大部分回报”、容忍波动、5–10 年想象力、增长优先于估值（官网理念 [V] H：https://www.lingotto.com/innovation/who-we-are ）。会对 NVDA、新能源给高分，对银行/保险给低分 | **中**：同属质量派，但有可操作的差异规则：高 ROCE/毛利、避开高杠杆/周期/资本密集行业（银行、大宗、航空）、不择时、按 FCF 收益率估值、对 AI capex 军备竞赛持怀疑（2026-01 信中关于 hyperscaler 芯片 capex 的论述 [V] H，同上 PDF） | 中：集中持有“收费站”型（评级、支付、铁路）+ 激进主义 + 气候；与 Buffett 重叠度高 |
| 欧洲队友友好 | 是（英国人；Lingotto 伦敦/都灵） | 是（英国；Fundsmith 英国 + 卢森堡 SICAV + 欧洲多语种站点） | 是（英国） |
| 判定（语料 ≥100 且可区分） | 语料：勉强通过 [M]；区分：通过 → **通过，但验证环节有阻断风险** | 语料：通过 [H]；区分：中等通过 → **通过** | 语料：不通过 → **淘汰** |

### R2.3 结论

**最终选择：Terry Smith（Fundsmith）** —— 与初始假设相反（初始假设 Anderson 优先）。理由：
1. 一手、成体系、持续更新到 2026-01 的语料（16 封年信，已核实），远超 100 片段门槛，且英文、欧洲队友友好；
2. 13F 验证可直接用 Fundsmith LLP（CIK 0001569205，Q3 2026 于 11-16 提交，42 只，已核实），与芯片/金融板块重合明显；
3. 区分度可通过显式规则做出来：“不买银行/保险/周期/大宗”、“高 ROCE + 不过度付价”、“对 AI capex 怀疑”，与 Buffett（持有 BAC/AXP/CVX/OXY）、段永平（AAPL/PDD/TSLA 集中、“不懂不做”）、Munger（心智模型、BYD 等）在金融和能源股上会给出不同分数。

**风险**：(a) 与 Buffett 区分度仅中等，perspective distinctiveness 评测可能显示 Smith≈Buffett——缓解：在 principle snippets 中刻意收录 Smith 与 Buffett 分歧的段落（银行、回购、杠杆、周期股）；(b) 2026 年 Smith 风格在调整（换手率创新高、修正“do nothing”），需按日期打标签；(c) 继任（Robins）——类似 Abel 问题：只把 Smith 署名的信归属给 Smith；(d) 13F 中混有 Smithson 仓位，用 ≥1% 权重过滤。

**备选：James Anderson（Lingotto）**。理由：区分度最高（唯一的成长/创新视角，最适合核能/新能源/芯片板块）。风险：(a) 13F 验证几乎不可用（Lingotto 13F 被其他策略主导）——若选他，验证只能改用“历史 SMT 持仓 vs. 2022 年前日期”的人工对照，且非 13F；(b) 2022 年后公开文本少、Lingotto 站点有入站条款、Money Maze 文字稿受密码保护；(c) BG 时期文章常为团队观点，需只取其署名内容；(d) BG 条款禁止复制到其他出版物 → 仅本地。
**如果团队把“视角区分度”置于“13F 验证”之上**，可交换主备，但需在报告中写明 Anderson 的 13F 验证不可靠。

Chris Hohn：语料不足 100 片段，淘汰。

---

## R3 — 语料清单（每位投资人一张表）

通用约定：所有片段只保存“短摘录（建议 ≤60 英文词 / ≤100 汉字）+ 来源 URL + 日期 + 片段 ID”，统一 ID 格式 `{investor}-{source}-{yyyy}-{nnn}`，例如 `WB-BRKLTR-1996-014`。

### R3.1 Warren Buffett（仅 ≤2025 年 Q4）

| 来源 | URL | 量 | 版权/条款 | 是否需爬取 | 语言 | 标注 |
|---|---|---|---|---|---|---|
| Berkshire 致股东信 1977–2024 | https://www.berkshirehathaway.com/letters/letters.html | 48 封 | 页面声明“ALL SHAREHOLDER LETTERS INCLUDE COPYRIGHTED MATERIAL REPRODUCED WITH PERMISSION” → 不可再分发 | 否，手动下载 48 个文件即可 | EN | [V] H |
| **2025 年度信（2026-02-28 发布）由 Greg Abel 撰写 → 排除** | https://fortune.com/2026/02/28/berkshire-hathaway-shareholder-letter-greg-abel-not-warren-buffett/ | — | — | — | — | [U] H（多家媒体一致） |
| 2025-11-10 “going quiet” 感恩节信（Buffett 本人） | https://fortune.com/2025/11/10/read-full-warren-buffett-retirement-letter-berkshire-hathaway-shareholders | 1 封（另有往年感恩节信） | Berkshire 新闻稿，版权同上 | 否 | EN | [U] M |
| CNBC Warren Buffett Archive（1994 起股东大会视频+同步文字稿，约 3000 页） | https://buffett.cnbc.com/ ；介绍 https://www.cnbc.com/2018/05/05/cnbc-launches-the-warren-buffett-archive.html | 30+ 场 | 使用条款未找到 [U]；CNBC 要求引用注明来源；按保守原则：仅人工阅读+短摘录，不爬取 | 否（人工） | EN | [U] M |
| 2026 年及之后的 Berkshire 13F/决策 | — | — | **不得归属 Buffett**（Abel 2026-01 起任 CEO） | — | — | known fact |

**可行性**：100–300 片段 **可达（H）**——仅致股东信即可提供 >300 个原则段落；手动下载、人工/半自动切段。

### R3.2 Charlie Munger（历史文本，已于 2023-11 去世）

| 来源 | URL | 量 | 版权/条款 | 爬取 | 语言 | 标注 |
|---|---|---|---|---|---|---|
| Wesco Financial 10-K（SEC EDGAR，1994–2011，年报中含 Munger 致股东信 [I]） | https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000105729&type=10-K | 约 17 份 10-K | SEC 公开文件，最安全 | 否（EDGAR 允许合规自动访问，需声明 UA、≤10 req/s） | EN | 10-K 存在 [V] H；信件位于其中 [I] M |
| Berkshire 年报中 Munger 部分（如 2014 “Vice Chairman's Thoughts”） | https://www.berkshirehathaway.com/letters/letters.html | 少量 | 同 Berkshire | 否 | EN | [I] M |
| Berkshire 股东大会 Q&A 中 Munger 发言（CNBC Archive 1994–2023） | https://buffett.cnbc.com/ | 大量 | 同上，条款未核实 | 否（人工） | EN | [U] M |
| Daily Journal 年会文字稿（2014–2023，第三方转写） | 例 https://latticeworkinvesting.com/category/daily-journal-annual-meeting ； https://hedgefundalpha.com/conferences/charlie-mungers-2016-daily-journal-annual-meeting-transcript/ | ~10 场 | 转写者版权；部分付费（如 Gumroad 笔记）→ 只用免费页面、短摘录、仅本地 | 否（人工） | EN | [U] M |
| 演讲（1994 USC “Worldly Wisdom”、1995 “Psychology of Human Misjudgment” 等） | 多为第三方转载，例 https://test2.ivey.uwo.ca/media/2975916/the-best-of-charlie-munger-1994-2011.pdf | ~10 篇 | 第三方汇编，版权不明 → 仅本地短摘录 | 否 | EN | [U] L |
| Poor Charlie's Almanack | — | — | 版权书 → **排除** | — | — | 按任务要求 |

**可行性**：100–300 片段 **可达（M-H）**；优先 EDGAR + Berkshire，Daily Journal 作补充。

### R3.3 段永平 Duan Yongping

| 来源 | URL | 量 | 版权/条款 | 爬取 | 语言 | 标注 |
|---|---|---|---|---|---|---|
| 雪球 “大道无形我有型” 帖子/问答 | https://xueqiu.com/law/agreement/terms_2023 ；robots https://xueqiu.com/robots.txt | 数千条 | **服务协议 三、5(2)/(7) 明确禁止爬虫/抓取工具/机器人软件；七、4 转载/引用需事先书面同意；robots.txt 屏蔽 ClaudeBot/GPTBot 等并声明未经许可禁止将雪球内容用于 AI 系统开发** | **禁止** | ZH | [V] H |
| 《大道：段永平投资问答录》（中信出版社 2025-05，赵理亚选编、芒格书院编，收录 2006–2025.04 公开内容） | https://www.huxiu.com/article/4292824.html （书讯/书评） | 1 本 | 版权书；购买后可人工阅读、**仅作“指向+短摘录”本地使用**，不得提交仓库；能否用于训练属灰区 → 建议只用于检索（RAG）不进 LoRA 训练集 | 否 | ZH | [U] M |
| 网易博客早期问答（2006–2012） | 网易博客已关停；网传汇编 PDF 来源不明 | — | 非授权汇编 → **不用** | — | ZH | [I] M |
| 2025-01-05 浙江大学交流实录（媒体整理） | https://www.thepaper.cn/newsDetail_forward_29854361 ； https://m.huxiu.com/article/3875526.html ； https://finance.ifeng.com/c/8gOiTYM8nxX | 约 2 万字 | 媒体版权；人工阅读、短摘录、注明出处 | 否 | ZH | [U] M |
| 2025-11 公开访谈（谈茅台等） | https://news.qq.com/rain/a/20251111A05SQ100 | 1 篇 | 同上 | 否 | ZH | [U] M |
| 其他媒体专访/报道（如 2025 “93 条道”） | https://finance.ifeng.com/c/8vLRssERfOR | 若干 | 同上 | 否 | ZH | [U] L |

**可行性**：100–300 片段 **可达但需人工（M）**：浙大实录 + 若干访谈约可得 60–100 条；再从已购书中人工摘录短句（标注页码，仅本地检索用）补足到 150–200。**不可**爬雪球；雪球帖子只能人工阅读，若要作为片段引用需注明“发布于雪球”与作者，且建议不纳入训练集。注意：中文语料 + 英文学生模型需双语评测。

### R3.4 Terry Smith（第 4 位，主选）

| 来源 | URL | 量 | 版权/条款 | 爬取 | 语言 | 标注 |
|---|---|---|---|---|---|---|
| Fundsmith Equity Fund 年度致股东信 2010–2025 | 最新：https://www.fundsmith.co.uk/media/4hcfd1pg/2025-fef-annual-letter-web.pdf ；2024：https://www.fundsmith.co.uk/media/pirmvyly/annual-letter-to-shareholders-2024.pdf | 16 封，约 6k 词/封（17 页） | Fundsmith 版权；禁止未经书面同意的公开/商业使用（.eu/.com 法律声明 [U]） | 否；fundsmith.co.uk 对自动请求返回 403 → **浏览器手动下载** | EN | [V] H（2025 信） |
| 半年度信 / 短版报告 | https://www.fundsmith.co.uk/media/uxvf5sjz/2025-short-form-report-for-the-twelve-months-ended-31-december-2025.pdf | ~15 份 | 同上 | 手动 | EN | [U] M |
| 股东大会视频（2016 起，2026-02 最新） | https://www.fundsmith.eu/tv | ~10 场 | 视频；官方文字稿未找到；第三方文字稿付费 → 不用 | 否 | EN | [U] M |
| Stewardship report | https://www.fundsmith.co.uk/media/ixubdiog/fundsmith-stewardship-report-2025.pdf | 年度 | 同上 | 手动 | EN | [U] M |
| 《Investing for Growth》等书、FT 专栏 | — | — | 版权书 / 付费墙 → **排除** | — | — | — |

**可行性**：200–300 片段 **可达（H）**，仅用年度信即可。

### R3.5 James Anderson（备选）

| 来源 | URL | 量 | 版权/条款 | 爬取 | 语言 | 标注 |
|---|---|---|---|---|---|---|
| Scottish Mortgage / Baillie Gifford 署名文章（2019 Managers' Review、2020 疫情投资、2022 告别对谈等） | https://www.scottishmortgage.com/en/uk/individual-investors/insights/ic-article/sm-articles-2022-managers-review-10000688 ； https://bailliegifford.com/en/uk/intermediaries/insights/ic-article/2020-q3-trust-41-investing-during-a-pandemic-10000697 | 约 20–40 篇 [I] | BG 版权，禁止复制到其他出版物；禁止 deep-link/framing（各地区条款略有不同）[U] M | 否（人工） | EN | [U] M |
| 2021 SMT AGM 文字稿 PDF | https://media.bailliegifford.com/mws/1m0csd2f/scottish-mortgage-agm-film-james-anderson-june-2021_transcript.pdf | 1 | 同上 | 否 | EN | [U] M |
| BG “Learning from Academia” 文集（含 “At The Extremes”） | https://media.bailliegifford.com/mws/biql3jrh/20230425082726_archived-baillie-gifford-learning-from-academia-anthology-jun-2022.pdf | 1 册 | 同上 | 否 | EN | [U] M |
| Ritholtz 访谈文字稿 2022 | https://ritholtz.com/2022/02/transcript-james-anderson/ | 1 | 站方版权 | 否 | EN | [U] M |
| Lingotto 官网理念页 | https://www.lingotto.com/innovation/who-we-are | 少 | 入站需确认条款与“专业投资者”身份 → 不纳入 | — | EN | [V] H |
| 2025 年后播客（Money Maze 等） | https://www.moneymazepodcast.com/podcast/james-anderson | 若干 | 文字稿需密码 → 不用；只可人工听写短句（灰区，不建议） | — | EN | [U] M |

**可行性**：100–150 片段 **勉强可达（M）**，以 2022 年前内容为主。

### R3.6 语料使用政策（建议写入 repo `docs/corpus_policy.md`）

1. **允许（仅本地，课程训练/检索）**：从上述一手公开来源人工下载的文件；切成短片段（≤60 英文词 / ≤100 汉字），每条带 `snippet_id, investor, source_title, url, date, author_verified(bool), language`。仅 SEC EDGAR 允许合规自动下载（声明 UA、限速）。
2. **禁止**：爬取雪球（ToS + robots 明确禁止，含 AI 用途）；绕过 403/登录/密码/付费墙/“专业投资者”入站门；使用付费转写稿、非授权汇编 PDF、版权书全文（Poor Charlie's Almanack、Investing for Growth 等）。
3. **永不提交到公开 GitHub**：任何原文全文/PDF、片段库原文（`data/corpus/raw/`、`data/corpus/snippets*.jsonl` 加入 `.gitignore`）、LoRA 训练集中含原文的部分、含原文的 teacher 提示日志。可以提交：来源清单（URL+元数据，无正文）、片段 ID 清单、处理脚本、自写的“原则概述”（用自己的话改写，标注来源 ID）。
4. **训练集处理**：student LoRA 只学 teacher 的打分与理由（teacher 输出中只引用片段 ID 与 ≤1 句短引文）；段永平的书/雪球内容只做检索不进训练集。
5. **时间与归属**：Buffett 只用 ≤2025 文本与 ≤2025Q4 13F；Abel 署名内容一律排除。Smith 只用其本人署名的信；Anderson 只用其署名内容（BG 团队文章排除或单独标 `author_verified=false`）。片段带日期，打分时做“as-of”过滤，避免未来信息泄漏。
6. **输出标注**：每个视角评分卡顶部固定显示 R8 免责声明，并显示“基于 N 条公开原则片段（ID 列表）”；不使用投资人照片/签名/第一人称口吻（“巴菲特视角模拟”而非“巴菲特说”）。

---

## R8-免责声明

**中文：**
本页面中的“投资人视角”为 AI 模拟，仅依据相关人物公开发表的投资原则进行推演，并非其本人观点，未经其本人或所属机构审阅、授权或认可。评分与理由可能存在错误或过时信息，13F 持仓仅用于事后对照验证。本内容仅用于 MIT 15.071 课程学习与研究，不构成任何投资建议或买卖证券的要约。

**English:**
The "investor perspectives" shown here are AI simulations inspired by principles these individuals have stated publicly; they are not the views of those individuals and have not been reviewed, authorized, or endorsed by them or their firms. Scores and rationales may be wrong or out of date, and 13F holdings are used only for after-the-fact validation. This is an MIT 15.071 course project for educational purposes only and does not constitute investment advice or an offer to buy or sell any security.

---

## 未核实项

1. CNBC Warren Buffett Archive 的具体使用条款（是否禁止抓取/AI 使用）——未找到原文；按保守原则仅人工使用。
2. Fundsmith.co.uk 自身法律声明全文（站点对自动请求返回 403），目前依据 .eu/.com 同类声明推断。
3. Baillie Gifford 条款中关于个人/非商业使用的确切措辞（地区版本不同）。
4. Wesco 10-K 中是否完整包含 Munger 致股东信（推断为年报附件，需逐份打开确认）。
5. Fundsmith LLP 13F 中哪些仓位属于 Smithson / 其他基金（推断小仓位来自 Smithson）。
6. Lingotto Innovation 的真实 AUM（$0.8B / $1.8B / 公司整体 $10–12.7B，来源互相矛盾）及其 2026 年持仓明细。
7. Anderson 加入 Lingotto 的确切日期（known fact 写 2023-05，本次未复核）；Money Maze 访谈日期（二手称 2025-06）。
8. TCI 2026 Q1 “$45.2B / 10 holdings”（known fact）未复核；H&H Q1 2026 “19 holdings / $20.0B” 未复核（仅提交日 5/19 已核实）。
9. 《大道：段永平投资问答录》的授权方式与是否允许摘录用于机器学习——未找到说明。
10. Anderson 署名文章的准确数量（20–40 为估计）。
