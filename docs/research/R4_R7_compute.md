# R4 / R7：算力、基座模型、训练配置、Teacher 成本与先例项目

> 调研日期：2026-12-03（截止 2026-12-08）。
> 标记说明：**[已核实]** = 已直接读到官方或一手页面；**[未核实]** = 只有第三方或二手来源；**[推断]** = 我根据已核实数据做的估算。置信度分高、中、低三档。
> 没有注册任何账号，也没有付费。

---

## R4

### R4(a) 免费或低成本 GPU（截至 2026-12）

| 平台 | GPU | 额度 | 单次最长连续运行 | 来源 / 状态 |
|---|---|---|---|---|
| **Google Colab 免费版** | 通常是 T4 16GB（型号"随时间变化"，不保证） | 不公开额度，动态分配 | **最长 12 小时**，空闲会断开 | 官方 FAQ：https://research.google.com/colaboratory/faq.html ："can run for at most 12 hours"、"Colab does not publish these limits" **[已核实，高]**；空闲约 90 分钟断开来自第三方 https://www.hivenet.com/es/post/google-colaboratory-gpu-complete-guide-to-free-cloud-gpu-access-and-limitations **[未核实，中]** |
| **Colab Pro / Pay-as-you-go** | L4 / A100（视余量） | 约 $9.99/月 = 100 compute units；T4 约 1.2 CU/h | 比免费版长，不保证 | 第三方 https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/ 、https://uw-madison-datascience.github.io/ML-X-Nexus/Toolbox/Compute/GoogleColab.html **[未核实，中]**（官方定价页 https://colab.research.google.com/signup 需登录才能看到） |
| **Kaggle Notebooks** | **T4 ×2**（各 16GB）；P100 据称已于 2026-09-15 下线 | **约 30 GPU 小时/周**（随需求浮动，每周六 UTC 重置） | **12 小时/会话**（TPU 为 9 小时） | https://www.kaggle.com/docs/notebooks 抓取失败（JS 渲染）。数据来自多个第三方：https://gabrubuilds.com/guides/kaggle-free-gpu/ 、https://miniaitools.com/news/kaggle-guide-free-gpu-and-perks-2026/ 、https://note.com/watelabo/n/n2f357db543a9?hl=en **[未核实，30h/12h 中高；P100 下线 低中]** |
| **MIT ORCD Engaging** | `mit_normal_gpu`：**L40S 48GB（页面写 44GB）与 H200 141GB**；`mit_preemptable`：多种 GPU，可被抢占 | 基础档免费。"If you have an MIT Kerberos account, then you can get an account on Engaging"，在 https://orcd-ood.mit.edu/ 登录后自动开户 | 文档未写死上限，用 `sinfo -p <partition>` 查；preemptable 的运行时间更长但会被打断 | https://orcd-docs.mit.edu/faqs 、https://orcd-docs.mit.edu/running-jobs/requesting-resources/ 、https://orcd.mit.edu/about-engaging-cluster **[已核实，高]**；每人 GPU 上限、排队时间都**未找到** |
| **MIT SuperCloud** | 文档未写 GPU 型号 | 需要填申请表，**并由导师或 PI 发邮件确认**，还要完成安全培训 | — | https://mit-supercloud.github.io/supercloud-docs/requesting-account **[已核实，高]**。审批周期**未找到**，5 天内拿到的风险很高，**不建议** |
| **Lightning AI Free** | T4 等，可中断机型 | 每月约 15 credits，相当于 T4 大约 22–80 小时（第三方说法不一致；2026-11 有一则"免费 GPU 小时 80→50"的报道） | 未找到 | https://lightning.ai/docs/platform/overview/faq/billing.md（官方写明可随时修改）、https://www.usagepricing.com/blueprint/activity/lightning-ai-2026-11-16-free-plan-gpu-hours-storage-cut **[未核实，低中]** |
| **Modal Starter** | T4 $0.54/h、L4 $0.74/h、A100-40G $2.19/h、A100-80G $2.69/h、H100 $4.29/h（按秒计费） | **每月 $30 免费额度**；研究生、实验室可申请**最多 $10k** 学术额度 | 按函数超时设置 | https://modal.com/pricing **[已核实，高]**；有第三方称不绑卡时只有 $5（https://www.mintlify.com/cheahjs/free-llm-api-resources/providers/trial/modal）**[未核实]** |
| **RunPod** | 4090 社区云约 $0.34/h，A100 PCIe 起价 $1.19/h | **没有通用免费额度**（初创或研究者 $25K 计划需要预约沟通） | 按量付费 | https://www.runpod.io/pricing ；https://dupple.com/reviews/runpod **[未核实，中]** |
| **Hugging Face ZeroGPU** | 只能用于 Spaces 推理 | 免费账号 5 分钟/天，PRO 40 分钟/天 | 不适合训练 | https://huggingface.co/docs/hub/spaces-zerogpu **[已核实，中]**（各版本文档数字不同） |

**GPU 建议**
1. **训练首选 MIT ORCD Engaging 的 `mit_normal_gpu`（L40S）**：免费，用 Kerberos 当天就能开户，48GB 显存可以直接做 bf16 LoRA，没有 12 小时会话限制的麻烦。**风险**：排队时间未知，H200 很抢手。应在 12/3–12/4 当天开户，并提交一个 10 分钟的测试作业摸清排队情况。
2. **备选 Kaggle T4（30 h/周，每人一份额度，3 人共约 90 h/周）**，用 QLoRA。也可以用 **Modal $30 免费额度**跑 A100-80G，约 11 小时，足够完成一次训练。
3. 每日批量推理：Kaggle 或 Colab 的 T4 足够（见 R4(c)）。

### R4(b) 7–9B 开源指令模型（截至 2026-12）

现状核查：
- **Qwen**：最新的小尺寸 dense 模型是 **Qwen3.5-9B**（2026-02/03 发布，Apache-2.0，混合 Gated DeltaNet + Gated Attention 结构，**带视觉编码器**，262K 上下文，201 种语言，默认开启思考，可关闭）。https://huggingface.co/Qwen/Qwen3.5-9B **[已核实，高]**。Qwen3.6、Qwen3.8 目前**只有 27B 及以上**的开源模型，没有 8–9B：https://github.com/QwenLM/Qwen3.8 **[已核实，高]**。
- **Qwen3-8B**（2025，Apache-2.0，8.2B，32K 原生上下文 / YaRN 可到 131K，`enable_thinking` 可关闭思考，100+ 种语言）。https://huggingface.co/Qwen/Qwen3-8B **[已核实，高]**
- **Ministral-3-8B-Instruct-2512**（2025-12 / 2026-01，Apache-2.0，8.4B LM + 0.4B 视觉，256K 上下文，支持中文）。https://huggingface.co/mistralai/Ministral-3-8B-Instruct-2512 **[已核实，高]**。注意 instruct 版本以 FP8 权重发布。
- **Gemma 4**：Apache-2.0，尺寸为 E2B、E4B、12B、26B-A4B、31B，**没有 7–9B 档**。https://www.theregister.com/2026/04/02/googles_gemma_4_open_weights/ **[未核实，中]**
- **Llama**：**没有找到** 2026 年新发布的 8B Llama。Llama 3.1-8B 使用 Llama Community License（需署名"Built with Llama"），中文能力也偏弱。**[未核实]**

关键约束：Unsloth 官方说 **"It is not recommended to do QLoRA (4-bit) training on the Qwen3.5 models"**；Qwen3.5-9B 用 bf16 LoRA 需要 **22GB** 显存，并且必须用 transformers v5；在 T4 上 Mamba/DeltaNet Triton kernel 编译会更慢。https://unsloth.ai/docs/models/qwen3.5/fine-tune **[已核实，高]**。T4 不支持 bf16，因此 **Qwen3.5-9B 在免费 T4 上基本跑不了**。[推断，高]

| 推荐 | 模型 | 许可（课程使用 / 公开 LoRA） | LoRA / QLoRA | 中英文 | QLoRA 训练显存 | 4-bit 推理显存 |
|---|---|---|---|---|---|---|
| **主选** | **Qwen3-8B** | Apache-2.0：可商用、可发布衍生权重；需附 LICENSE 并注明修改 **[已核实]** | Unsloth、PEFT、TRL 都成熟；Unsloth 说 Qwen3-14B 能放进 T4 16GB https://unsloth.ai/docs/models/qwen3-how-to-run-and-fine-tune **[已核实]** | 中文是 Qwen 的强项 [推断，高] | 8B QLoRA 最低约 6GB（https://unsloth.ai/docs/get-started/fine-tuning-for-beginners/unsloth-requirements **[已核实]**）；seq 2048、bs1 加梯度检查点时实际约 9–12GB [推断，中] | 约 5.5–7GB 加 KV cache [推断，中] |
| 升级选项（仅限 L40S/A100 可用时） | **Qwen3.5-9B**（只加载文本部分） | Apache-2.0 **[已核实]** | **只建议 bf16 LoRA，22GB** **[已核实]** | 更新，基准更强（来源是二手）[未核实] | 不建议 QLoRA | 约 6–8GB；在 vLLM/T4 上对混合结构的支持**不确定** |
| 备选 | Ministral-3-8B | Apache-2.0 **[已核实]** | 生态较新，adapter 只有 14 个 | 支持中文，但中文语料占比可能低于 Qwen [推断，中] | 与上类似 | 与上类似 |

**结论**：**用 Qwen3-8B（非思考模式，`enable_thinking=False`）加一个 QLoRA adapter**。它在 T4 和 L40S 上都能跑，风险最低。如果 Engaging L40S 排队顺利，可以拿 Qwen3.5-9B bf16 LoRA 做对比实验（加分项，但不是关键路径）。

### R4(c) 训练栈与最小可行配置

**栈**：Unsloth（底层是 TRL `SFTTrainer` 加 PEFT），版本固定。用 Qwen3 chat template，在 system 里加 `<investor=duan_yongping>` 这样的标签，只对 assistant 部分计算 loss（`train_on_responses_only`）。输出格式统一成 JSON：`{"score":..,"rationale":..}`。

**最小可行配置**（约 3,000 条，平均 1.5–2k token）：
```
base: unsloth/Qwen3-8B-unsloth-bnb-4bit   (T4) / Qwen3-8B bf16 (L40S/A100, LoRA)
max_seq_length: 2048 ；packing=False（样本已接近 2k）
LoRA: r=16, alpha=16~32, dropout=0, target=q,k,v,o,gate,up,down
lr=2e-4, cosine, warmup 3%, epochs=2（先跑 1 个 epoch 看验证集）
per_device_bs=1, grad_accum=16（有效 batch 16）→ 约 190 步/epoch
gradient_checkpointing="unsloth", optim=adamw_8bit, fp16(T4)/bf16(L40S/A100)
留出 10% 验证集；按日期切分，防止泄漏
```

**时间与显存估算** [推断，中低。按约 5.25M token/epoch、训练 FLOPs ≈ 6–8×8B×tokens、MFU 25–40% 粗算，**需要用 20 步实测校准**]：

| 硬件 | 方式 | 显存 | 每 epoch | 2 epochs |
|---|---|---|---|---|
| T4 16GB（Kaggle/Colab） | QLoRA fp16 | 约 9–12GB | 约 3.5–5 小时 | 约 7–10 小时：**接近 12 小时会话上限**，必须每 50 步存 checkpoint 并支持续训 |
| L4 24GB（Colab Pro / Modal） | QLoRA | 约 10–12GB | 约 1.5–2 小时 | 约 3–4 小时 |
| L40S 48GB（Engaging） | bf16 LoRA | 约 22–26GB | 约 40–60 分钟 | 约 1.5–2 小时 |
| A100 40/80GB | bf16 LoRA | 约 22–26GB | 约 30–45 分钟 | 约 1–1.5 小时（Modal 上约 $3–4） |

参考点：FinGPT 用 Llama2-13B 做 QLoRA，在单张 RTX 3090 上 4.15 小时（76.8K 条短样本）。https://github.com/AI4Finance-Foundation/FinGPT **[已核实]**

**每日推理**（45 只股票 × 4 位投资人 = 180 条；假设输入约 2k、输出约 400 token）：
- 合计约 360k prefill token 加约 72k 生成 token。
- **vLLM 加 AWQ/GPTQ 4-bit（或 merge 后量化），单张 T4**：批量生成预计 150–400 tok/s 总吞吐，**约 5–15 分钟跑完** [推断，中]。
- **HF `generate` 加 bitsandbytes 4-bit 加 LoRA（未合并）**，batch 8：约 30–80 tok/s，**约 20–45 分钟** [推断，中]。
- 两种都在 Kaggle 或 Colab 免费额度内（每天不到 1 GPU 小时）。如果用 vLLM，T4 上要用 fp16，不能用 bf16。

### R4(d) Teacher 成本（Claude API）

**官方价格**（https://platform.claude.com/docs/en/about-claude/pricing ，2026-12-03 抓取）**[已核实，高]**：模型名确认为 `claude-sonnet-5-5`、`claude-haiku-5-5`、`claude-opus-5-5`。

| 模型 | 输入 | 5 分钟缓存写 | 1 小时缓存写 | 缓存读 | 输出 | Batch 输入 / 输出 |
|---|---|---|---|---|---|---|
| Claude Opus 5.5 | $4 | $5 | $8 | $0.20 | $20 | $2 / $10 |
| **Claude Sonnet 5.5** | $2 | $2.50 | $4 | $0.10（0.05×） | $10 | $1 / $5 |
| **Claude Haiku 5.5**（≤100K prompt） | $0.10 | $0.125 | $0.20 | $0.01 | $0.50 | $0.05 / $0.25 |

（单位：USD/MTok。Batch 是 5 折，并且"multipliers stack"，可与缓存叠加。缓存最小长度：Sonnet 5.5 和 Haiku 5.5 都是 512 token；最多 4 个断点。https://platform.claude.com/docs/en/build-with-claude/prompt-caching **[已核实]**）

**假设**：2,700 次调用 × 6k 输入 × 600 输出，即输入 16.2M token、输出 1.62M token。缓存情景：每位投资人的 system prompt 加原则片段约 3k token 可共享缓存（4 个前缀），另外 3k 是每条样本不同的内容（检索片段加基本面）。

| 情景 | Sonnet 5.5 | Haiku 5.5 | （参考）Opus 5.5 |
|---|---|---|---|
| 标准，无缓存 | **$48.6** | $2.43 | $97.2 |
| Batch（-50%） | **$24.3** | $1.22 | $48.6 |
| 缓存 3k 共享前缀（缓存写约 $0.4） | 约 $33.6 | 约 $1.70 | 约 $66 |
| **Batch + 缓存（推荐）** | **约 $16.8** | **约 $0.85** | 约 $34 |
| 附加：如果每次多出约 1,500 thinking token（按输出计费） | +$40.5（标准）/ +$20.3（batch） | +$2.0 / +$1.0 | +$81 / +$40.5 |

**要点**：
- Sonnet 5.5 和 Haiku 5.5 **默认开启自适应思考**，thinking token 按输出价计费（Sonnet 默认 effort=high，Haiku 默认 medium）。打标签时建议设 `output_config.effort="low"`；Sonnet 5.5 如需完全关闭，用 `thinking:{type:"between_tools"}`，不能用 `disabled`，否则返回 400。来源是 Claude API 官方技能文档或迁移指南（https://platform.claude.com/docs/en/about-claude/models/whats-new-claude-5-5 未单独抓取）**[已核实于 SDK 文档，中高]**。
- Claude 4.7 及以后的 tokenizer 对同一段文本会多出约 30% token，因此"6k 输入"应该用 `count_tokens` 实测。中文片段的 token 密度也可能更高。https://platform.claude.com/docs/en/about-claude/pricing **[已核实]**
- Batch：大多数在 1 小时内完成，但**最长 24 小时**，超时会过期；Batch 中的缓存命中是 best-effort，官方建议用 **1 小时 TTL 缓存**。https://platform.claude.com/docs/en/build-with-claude/batch-processing **[已核实，高]**
- API **没有免费额度**，最少充值 $5。官方页面提到可能有学术折扣，需要联系销售。**[已核实]**
- **预算建议**：主标签用 Sonnet 5.5 + Batch + 缓存，effort 设为 low，约 $17–25。算上试跑和重打标签（×2），**总预算约 $40–60**。Haiku 5.5 可用于 prompt 迭代和消融（不到 $3）。

---

## R7 先例项目

| 项目 | 许可 | 结构 / 可复用部分 | README 必须引用 | 建议 |
|---|---|---|---|---|
| **virattt/ai-hedge-fund** https://github.com/virattt/ai-hedge-fund | **MIT**，"Copyright (c) 2024 Virat Singh"（https://raw.githubusercontent.com/virattt/ai-hedge-fund/main/LICENSE）**[已核实]** | 已重构为 `hedge_fund/`（signals、data、portfolio、risk、backtesting 等）。LLM 投资人 agent 有 **Buffett、Munger、Graham、Lynch、Druckenmiller**；"an agent is just a system prompt"，接口是 `AlphaModel.predict(ticker,date,data_client)->Signal`，`Signal.value∈[-1,1]`，另有 reasoning；"The LLM never touches the trade"。https://github.com/virattt/ai-hedge-fund/blob/main/hedge_fund/README.md **[已核实]**。可复用：persona prompt 的写法、`signals/buffett.py` 模板、point-in-time 数据和"T 日收盘决策、T+1 执行"的回测约定。**没有段永平 agent**。旧版本中更多 persona（如 Cathie Wood、Burry 等）**[未核实]** | 如果复制或改写代码或 prompt：必须保留 MIT 版权与许可声明；README 写明"Adapted from virattt/ai-hedge-fund (MIT)" | **复用（改写 prompt 结构和 Signal 接口）加引用** |
| **TauricResearch/TradingAgents** https://github.com/TauricResearch/TradingAgents | **Apache-2.0** **[已核实]** | 当前版本：主 agent 加 Equity Research、Macro、Quant、Risk 四个专家 agent；支持 Anthropic、OpenAI、vLLM、Ollama 等。可借鉴多角色辩论或风险评审的思路，作为 teacher prompt 的设计参考 | BibTeX：Xiao, Sun, Luo, Wang, "TradingAgents: Multi-agents LLM financial trading framework", arXiv:2412.20138 (2024) **[已核实]**；若复制代码需附 Apache 许可和 NOTICE | **只引用思路，不复用代码**（架构比我们重） |
| **AI4Finance FinRobot** https://github.com/AI4Finance-Foundation/FinRobot | **Apache-2.0**（商标另有政策）**[已核实]** | V2 桌面版（PydanticAI）、V1 equity report、V0 AutoGen。"Numbers are code-calculated"，叙述由 LLM 完成：我们的 teacher 可以采用这条原则（基本面用代码算好再给 LLM）。数据源：FMP、Finnhub、yfinance、SEC EDGAR | 引用 arXiv:2405.14767（Yang et al., 2024）；用到 equity 部分时加 ICAIF'24 两篇 | **借鉴设计原则加引用** |
| **AI4Finance FinGPT** https://github.com/AI4Finance-Foundation/FinGPT | **MIT**（"for academic purposes"）**[已核实]** | 金融领域 LoRA/QLoRA 微调的先例（Llama2、ChatGLM2、Qwen-7B），提供 RTX 3090 上的 QLoRA 时间和成本参考，以及中文市场的 v1 版本；有 fingpt-sentiment 等数据集。可作为"低成本 LoRA 金融微调"的相关工作 | 引用 "FinGPT: Open-Source Financial Large Language Models" arXiv:2306.06031 | **只作相关工作引用**（训练代码已过时，我们用 Unsloth） |

**总体建议**
- **复用**：ai-hedge-fund 的 persona-prompt 加 Signal(value, reasoning) 结构、point-in-time 回测约定（MIT，保留版权声明）。
- **自己做**：段永平的中文原则检索与 persona（没有任何先例）、teacher→student 蒸馏数据管线、单 adapter 多投资人标签方案、每日批量打分。
- **必须引用**：ai-hedge-fund（MIT 声明）、TradingAgents（arXiv:2412.20138）、FinRobot（arXiv:2405.14767）、FinGPT（arXiv:2306.06031）、Qwen3 技术报告与 Apache-2.0、Unsloth、TRL、PEFT。
- 发布 LoRA 时：在 HF model card 写明 base 是 Qwen3-8B（Apache-2.0），附 LICENSE，注明"not financial advice"（与上述项目的免责声明一致）。需要注意：teacher 标签由 Claude 生成，用 Claude 输出训练其他模型可能受 Anthropic 使用条款约束，**发布前应自行核对 Anthropic Usage Policy / Commercial Terms 中关于训练竞争模型的条款**（本次**未核实**）。

---

## 未核实项

1. Kaggle 的 30 h/周、12 h/会话，以及 P100 于 2026-09-15 下线：官方 docs 是 JS 页面，没抓到，只有第三方来源。
2. Colab Pro 的价格、CU 数和 GPU 型号：官方页面需要登录。免费版 90 分钟空闲断开同样只有第三方来源。
3. MIT Engaging：每人 GPU 上限、`mit_normal_gpu` 最长作业时间、实际排队时间都**未找到**（需登录后用 `sinfo` 查）。SuperCloud 审批周期**未找到**。
4. Lightning AI 免费额度的具体小时数（22、50、80 h 三种说法）；Modal 不绑卡时是 $5 还是 $30。
5. Gemma 4 的尺寸列表，以及 2026 年是否有新的 Llama 8B：只有二手来源；没有找到 Llama 8B 新版本。
6. Qwen3.5-9B 的"超越 GPT-OSS-120B"基准只有二手来源；vLLM 在 T4 上对 Qwen3.5 混合结构的支持未确认。
7. **所有训练时间和推理吞吐数字都是推断**，需要用 20 步试跑或 10 条推理实测校准。
8. 自适应思考的默认 effort 和关闭方式来自 Claude API SDK 文档（技能内置文档），没有单独抓取 docs 页面。
9. 用 Claude 输出微调并公开发布 adapter 的条款合规性：未核实。
10. ai-hedge-fund 旧版本中其他 persona 的完整列表：未核实。
