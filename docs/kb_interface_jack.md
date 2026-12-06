# 接口对齐：`search_kb` 怎么接到打分上

写给：Jack（投资人知识库）｜来自：lulu｜2026-12-05

我这边的打分流程已经跑通了：

- 3 只股票 × 3 位投资人的冒烟测试全部成功，在 Haiku 上成本不到 $0.01。
- 现在检索用的是一个占位版本（`src/agents/kb_stub.py`）：每位投资人只有 6 条我们自己写的原则，而且不管查什么都返回同样 6 条。
- 你只需要建 `src/kb/search.py`，打分代码（`src/agents/score.py`）会自动改用你的，我这边不用改任何代码。

## 1. 函数签名

```python
def search_kb(investor: str, query: str, k: int = 6, before_date: str | None = None) -> list[dict]
```

- `investor`：`"buffett"` / `"munger"` / `"duan"`，只返回该投资人的内容。
- `query`：英文字符串，内容见第 3 节。
- `k`：返回条数，默认 6，按相关度从高到低排。
- `before_date`：`"YYYY-MM-DD"` 或 `None`，含义见第 2 节。
- 另外请在 `search.py` 里定义一个模块常量 `KB_VERSION`（例如 `"jack_v1"`），每次语料或 embedding 模型变了就改一下。打分结果会记录这个版本，这样用占位原则打的分和用你的库打的分可以分开存、分开比较。

每条返回一个 dict，字段如下：

| 字段 | 例子 | 要求 |
|---|---|---|
| `id` | `B-0142` | 前缀固定：B（Buffett）、M（Munger）、D（Duan）。同一条内容的 id 必须固定，重建索引也不能变，因为打分结果里存的就是这个 id |
| `investor` | `buffett` | |
| `source_id` | `brk_letter_1989` | 出处，前端展示用 |
| `date` | `1990-03-02` | 发表日期 |
| `type` | `letter` / `transcript` / `interview` / `post` / `book` | |
| `text` | 原文片段 | 建议 100–300 词。中文原文可以直接返回，Claude 能读 |

## 2. `before_date`（防止"看到未来"）

- 只返回 `date < before_date` 的内容。历史回测时，2025-08 的打分不能引用 2026 年的文章。
- 每条都必须有日期。没有确切日期的，填一个保守的、偏晚的日期（比如只知道年份就填当年 12-31），并在 `source_id` 里注明是估计的。
- 按之前定的规则：Buffett 的材料只用到 2025 Q4；13F 持仓只有 2024 年及以前的可以进知识库，2025 年及以后的只用于评估。

## 3. 你会收到什么样的 query

query 由三部分组成，用逗号连接：这家公司的生意类型、它当前数据里突出的特点、一个固定结尾。特点由财务指标和价格按阈值自动生成（代码在 `src/agents/render.py` 的 `query_for()`），所以同一只股票在不同日期的 query 会变。下面是 2026-12-04 的真实例子：

```
NVDA  chip designer, technology, very high margins, pricing power, high return on capital, rapid growth, is it durable, sharp price fall, market fear, moat, management, margin of safety
CEG   power generator and utility, nuclear plants, electricity prices, capital intensive, heavy capex, thin free cash flow, rapid growth, is it durable, sharp price fall, market fear, large buybacks and dividends, moat, management, margin of safety
JPM   bank, deposits and loans, balance sheet leverage, credit risk, moat, management, margin of safety
OKLO  power equipment and reactor maker, new technology, unprofitable, speculative, low return on capital, sharp price fall, market fear, moat, management, margin of safety
BRK-B insurance float and conglomerate, moat, management, margin of safety
```

可能出现的特点词一共就这些，语料里最好每类都有对应的段落：

- 盈利：`unprofitable, speculative` / `very high margins, pricing power` / `high return on capital` / `low return on capital`
- 现金与负债：`capital intensive, heavy capex` / `thin free cash flow` / `high debt` / `balance sheet leverage, credit risk`（银行）
- 增长：`rapid growth, is it durable` / `shrinking revenue`
- 估值与价格：`expensive valuation` / `low valuation` / `sharp price fall, market fear` / `strong price rally, popular stock`
- 回报股东：`large buybacks and dividends`
- 生意类型：铀矿与核燃料、电力公司、反应堆与电力设备、太阳能、芯片设计、代工、IDM、芯片设备、存储、银行、投行、支付网络、评级与数据、保险

## 4. 技术要求

- **多语言：** query 是英文，但段永平的语料主要是中文，所以 embedding 要选多语言模型（例如 bge-m3、multilingual-e5），否则中文内容基本检索不到。
- **结果固定：** 同样的输入必须返回同样的结果。我的缓存按 prompt 内容的 hash 存，结果一变就要重新调用 API、重新付费。
- **速度：** 每次 1 秒以内，查询时不访问网络。历史批量打分大约要调用 1,600 次。
- **去重：** 相似度很高的片段只返回一条，尽量让 6 条来自不同出处。

## 5. 合规（之前定过，再提醒一次）

- 原文、PDF、向量库文件都不进 git。`data/kb/`、`data/corpus/`、`data/vectordb/` 已经在 `.gitignore` 里。
- 可以用 Claude 从原文里抽取、整理内容，但不能拿 Claude 的输出去训练或微调任何模型。

## 6. 每天的打分在本地跑（已定）

- GitHub Actions 只负责每天拉取结构化数据（SEC、国债、EIA、13F），不跑打分。
- 打分在我电脑上跑，所以我本地需要一份完整的知识库：
  - 建库脚本（切分、embedding、建索引）提交到 git，放在 `src/kb/` 下；
  - 语料原文通过私下渠道发给我（例如网盘链接），不进 git；
  - 我在本地运行你的建库脚本，生成向量库。
- 建库时请把 embedding 模型名和版本写死。不同版本建出来的库，检索结果会不一样。

## 7. 时间和验收

- 建议 12/6 晚上前先给一个最小可用版本。哪怕只是一个 JSON 文件加 BM25 关键词检索都行，只要签名和字段一致，我就能接上去测。向量库可以之后再换，我这边不用改。
- 写好后用这条命令自测：

```bash
python -c "from src.kb.search import search_kb; [print(c['id'], c['date'], c['text'][:80]) for c in search_kb('duan', 'chip designer, technology, very high margins, pricing power, rapid growth, is it durable, moat, management, margin of safety', k=6, before_date='2025-06-30')]"
```

  能返回 6 条，日期都早于 2025-06-30，就说明接口对上了。

- 接好之后，我会把用占位原则打的分和用真实检索打的分做对比，看 RAG 对结果有没有实际影响。这个对比也会放进 presentation。


