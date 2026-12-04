# R6 股票池（Universe）与 13F 持仓交叉核对

> 编写日期：2026-12-03 ｜ 用途：MIT 15.071 课程项目每日监控股票池 ｜ 输出文件：`data/universe.csv`

## 1. 选股逻辑

- **三个板块，各 16 只，共 48 只**（目标约 15 只/板块，每个板块额外加入 1 只中盘或与候选投资人重叠的标的）。
  - **核能/新能源（16）**：铀矿/燃料 CCJ, UEC, NXE, LEU；公用事业/运营商 CEG, VST, TLN, NEE, DUK, SO；设备/反应堆/SMR BWXT, OKLO, SMR, GEV；清洁能源 FSLR, ENPH。
  - **芯片（16）**：设计 NVDA, AMD, AVGO, QCOM, ARM, MRVL, CRDO；代工/IDM TSM, INTC；设备 ASML, AMAT, LRCX, KLAC；存储 MU；模拟 TXN, ADI。
  - **金融（16）**：银行 JPM, BAC, WFC, C, GS, MS, ALLY；支付 V, MA, AXP；评级/数据 MCO, SPGI；资管/券商 BLK, SCHW；保险 BRK-B, CB。
- **筛选标准**：美国上市（允许 ADR/纽约注册股，如 TSM, ASML, ARM）；流动性好；价格历史 ≥1 年（近年 IPO/分拆：ARM 2023-09、GEV 2024-04、OKLO 2024-05 SPAC、TLN 2024-07 转 Nasdaq、CEG 2022-02，均已满足）；新闻覆盖度高；大中盘混合。
- **加入 CRDO**：既是 AI 互连芯片中的中大盘代表，又同时被段永平(H&H)和 Fundsmith 持有，有利于后续投资人对照分析。
- **加入 ALLY**：作为金融板块的中盘代表（市值约 $10–15B，处在大/中盘边界），且为伯克希尔持仓。
- **cap_size**：large ≥ $10B，mid $2–10B，small < $2B；数值为 2026-11 前后新闻/行情页的近似值，**未逐只按同一日期核实**。
- **上市状态抽查（网络搜索）**：NEE 于 2026-05-18 宣布全股票收购 Dominion（D），交易尚未完成，存续公司保留 NEE 代码，已在 notes 中标注事件风险；MRVL 2026-02 完成 Celestial AI / XConn 收购，代码不变；OKLO、SMR 2026 年股价跌 60%+，SMR 可能已降为小盘（约 $3–5/股）；TLN、ALLY、ENPH、CRDO 等未发现退市/改代码/被并购的消息。注意：Skyworks–Qorvo 合并悬而未决，故未纳入 SWKS/QRVO。

## 2. 13F 数据来源（各持有人）

数据均来自 **13f.info**（公开页面及其页面所用的公开 JSON 数据端点，无需登录），并用 **dataroma.com** 交叉核对伯克希尔、H&H、Fundsmith、TCI 四家的持仓列表（两者完全一致）。未直接抓取 sec.gov（避免发送身份信息的 User-Agent）；下表 EDGAR 链接按 accession number 拼接，**未实际打开核验**。

| 持有人 | 季度（报告期） | 提交日期 | 持仓数 | 来源 URL | EDGAR（按 accession 拼接） |
|---|---|---|---|---|---|
| Berkshire Hathaway（CIK 1067983）— **Greg Abel 任 CEO（2026-01 起）时期的持仓，即“Abel 时代”**，不应等同于巴菲特个人选股 | Q3 2026（2026-09-30） | 2026-11-16 | 30 | https://13f.info/13f/000119312526463399-berkshire-hathaway-inc-q3-2026 ；https://www.dataroma.com/m/holdings.php?m=BRK | https://www.sec.gov/Archives/edgar/data/1067983/000119312526463399/ |
| 段永平 H&H International Investment, LLC（CIK 1759760） | Q3 2026（2026-09-30） | 2026-11-16 | 16 | https://13f.info/13f/000175976026000008-h-h-international-investment-llc-q3-2026 ；https://www.dataroma.com/m/holdings.php?m=HH | https://www.sec.gov/Archives/edgar/data/1759760/000175976026000008/ |
| Fundsmith LLP（CIK 1569205） | Q3 2026（2026-09-30） | 2026-11-16 | 42 | https://13f.info/13f/000156920526000014-fundsmith-llp-q3-2026 ；https://www.dataroma.com/m/holdings.php?m=FS | https://www.sec.gov/Archives/edgar/data/1569205/000156920526000014/ |
| TCI Fund Management（CIK 1647251） | Q3 2026（2026-09-30） | 2026-11-16 | 12 | https://13f.info/13f/000164725126000011-tci-fund-management-ltd-q3-2026 ；https://www.dataroma.com/m/holdings.php?m=tci | https://www.sec.gov/Archives/edgar/data/1647251/000164725126000011/ |
| Baillie Gifford & Co（CIK 1088875）— **仅作为 James Anderson 的代理变量；Anderson 已于 2022 年离开 Baillie Gifford，该 13F 不代表其本人持仓** | Q3 2026（2026-09-30） | 2026-11-09 | 283 行（278 个代码） | https://13f.info/13f/000108887526000074-baillie-gifford-co-q3-2026 | https://www.sec.gov/Archives/edgar/data/1088875/000108887526000074/ |

说明：13F 只披露美国 13(f) 证券的多头头寸（含 ADR），不含空头、非美股、现金以及获准保密处理的头寸；数据为季末快照，有约 45 天滞后。

## 3. 重叠统计（我们 48 只股票中被各持有人持有的数量）

| 持有人 | 核能/新能源 | 芯片 | 金融 | 合计 | 重叠代码 |
|---|---|---|---|---|---|
| Berkshire（Abel 时代） | 0 | 0 | 5 | 5 | BAC, ALLY, AXP, MCO, CB |
| 段永平 H&H | 0 | 2 | 1 | 3 | NVDA, CRDO, BRK-B |
| Fundsmith | 1 | 3 | 2 | 6 | GEV, CRDO, TSM, TXN, V, MA |
| TCI | 0 | 0 | 3 | 3 | V, MCO, SPGI |
| Baillie Gifford（Anderson 代理） | 4 | 13 | 4 | 21 | VST, NEE, SO, ENPH; NVDA, AMD, AVGO, ARM, MRVL, TSM, INTC, AMAT, LRCX, KLAC, MU, TXN, ADI; MA, MCO, SPGI, BRK-B |

**第 4 位投资人候选的结论：**
- **按绝对重叠数，Baillie Gifford 最多（21/48，三个板块全覆盖）**。但需注意：它是全公司口径的 13F，持仓 283 行，覆盖面大，重叠多是“广撒网”的结果，而不是集中押注；并且 Anderson 2022 年已离开，用它作为 Anderson 的代理很弱。
- **在集中型投资人中，Fundsmith 重叠最多（6/48），且是唯一三个板块都有重叠的**（GEV / CRDO, TSM, TXN / V, MA），持仓 42 只，信号更“有观点”。
- **段永平 H&H**：只重叠 3 只（集中于芯片 NVDA、CRDO），2026Q3 大幅减持 NVDA（据第三方报道约 -63%，未核实），核能板块无重叠。
- **TCI**：3 只，全部在金融（V, MCO, SPGI），持仓仅 12 只，与核能/芯片无交集。
- 伯克希尔：5 只，全部在金融；核能、芯片零重叠。
- 若以“与三个板块都有交集 + 信号集中”为标准，建议第 4 位优先考虑 **Fundsmith**；若以覆盖面为标准则是 Baillie Gifford（但须在报告中写明 Anderson 已离职这一限制）。

## 4. 未核实项

1. 13F 持仓仅来自第三方镜像（13f.info JSON + dataroma 页面），**未在 sec.gov EDGAR 原始 infotable XML 上核对**；上表 EDGAR 链接为拼接所得，未打开验证。
2. Baillie Gifford 的匹配按代码进行（另按发行人名称抽查了 ASML、Cameco、Qualcomm、First Solar、Constellation、NuScale、Oklo、BWX，均未出现）；仍可能因代码映射差异（如 BRK.B/BRK-B 已做统一）漏配。
3. 各股 cap_size 为近似值（来源日期不一）：LEU（来源给出约 $1.8B 至 $4B+，相互矛盾）、SMR（可能已为小盘）、ALLY（大/中盘边界）、CRDO（来源间 $19–31B）需在建模前用统一日期的行情数据重新分类。
4. 上市状态抽查只覆盖部分代码（NEE、TLN、OKLO、SMR、UEC/NXE/LEU、MRVL、ALLY、ENPH、CRDO）；其余大盘股（JPM、QCOM、ASML 等）未逐只搜索 2025–2026 并购/改代码消息，基于常识判断仍正常上市。
5. NEE–Dominion 合并的进展（监管审批状态、预计完成时间）未进一步核实。
6. 段永平 2026Q3 减持 NVDA 幅度、新建仓 SpaceX（SPCX）等细节来自第三方报道，未核实。
7. 伯克希尔 13F 不含可能获准保密处理的头寸；Abel 时代的买卖由谁决策（Abel / 投资经理 Todd Combs、Ted Weschler 等）未核实。
8. BRK-B 的 held_berkshire 填 N（自身，不适用）。
