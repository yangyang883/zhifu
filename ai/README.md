# ai/ 模块说明与冻结配置（组员1）

本目录是 PathPilot 的 AI 侧：模型调用、意图解析、记忆作用域、接地核验与个人信号。
本文只记录**已冻结、可复验**的东西，不写"计划中"的配置。

## 一、文件职责

| 文件 | 职责 | 关键约束 |
| --- | --- | --- |
| `provider.py` | Qwen 兼容 Provider、配置读取、错误分类、脱敏 | 非 2xx 日志带 endpoint/model/key 指纹；不打印密钥 |
| `agent_protocol.py` | 工具调用协议：结构化解析、正文回收、证据编号绑定 | 业务动作（`propose_action`）禁止正文回收，必须结构化协议 |
| `intent_parser.py` | 统一解析入口（mock / qwen 两条来源，消解与校验同一套） | 无长期表达时长期记忆降为当前规划 |
| `intent_schema.py` | `intent-v1` 契约与 `PROMPT_VERSION` | 版本单一来源 |
| `turn_context.py` | 一轮上下文（身份、方案、历史、待澄清、生效偏好） | 带历史必须有 student+session；历史轮次必须早于本轮 |
| `factcheck.py` | 确定性事实核验（学分 / 课名 / 类别 / 学籍 / 编号归属） | 未知不等于假；字段缺失一律跳过 |
| `profile.py` | 个人语义理解（目标 / 兴趣 / 强项 / 弱项 / 负担） | 证据等级固定 `USER_DECLARED`，不写成官方事实 |
| `memory_keys.py` | 长期表达判定 | 仅明确长期表达或记忆请求才允许长期作用域 |
| `prompts/` | 版本化 Prompt：`pathpilot_v1` / `v1_1` / `v1_2` / `academic_agent` | 版本一旦冻结不再漂移；`PROMPT_VERSION` 从 `intent_schema` 导入 |

## 二、冻结的模型配置样例（真实可复验）

| 项 | 冻结取值 | 说明 |
| --- | --- | --- |
| `QWEN_BASE_URL` | `https://dashscope.aliyuncs.com/compatible-mode/v1` | 必须带 `/compatible-mode/v1`、不带尾斜杠 |
| `QWEN_MODEL` | `qwen-plus` | 评测与验收统一用这个模型 |
| `QWEN_TIMEOUT` | `32` | 单次 Provider 调用；Native 总预算 70s，Vite 代理 115s，前端 120s |
| `QWEN_TEMPERATURE` | `0` | 意图解析要求确定性 |
| `PROMPT_VERSION` | `ai.intent_schema.PROMPT_VERSION` | 当前 `pathpilot-intent-v1.2.9`；**改 Prompt 必须换版本号** |

两个 `prompt_version` 不是同一字段，复验时不要混为一谈：

- **意图解析**（`IntentParser`）用 `pathpilot-intent-v1.2.9`，随 `ai/prompts/` 版本化文件走。
- **Native Agent 工具轮**（`backend/app/native_runtime.py`）在工具回执里标 `native-runtime-v1`，
  表示"这是 Native 运行时发出的工具调用"，不表示意图 Prompt 的版本。

`.env.example` 是唯一入库的样例；`.env` 已被 `.gitignore` 忽略，**任何密钥不得进入 Git**。

## 三、密钥安全

- Provider 发请求前调用 `check_real_call()`，缺 `QWEN_BASE_URL/MODEL/API_KEY` 直接抛 `E-QWEN-NO-CREDENTIAL`，不会发出无凭据请求。
- 终端与证据只输出 `sha256(api_key)[:12]` 指纹、长度、是否 `sk-` 前缀，不输出密钥本体。
- `git grep` 密钥检查只允许命中测试里的假常量（如 `sk-0123456789abcdef...`）。

## 四、复验命令

```bash
# 1) 环境与凭据（真实最小请求，输出可贴群里的脱敏 JSON）
python scripts/member1/qwen_env_doctor.py --live --json

# 2) 六场景能力探针（真实 qwen-plus）
python scripts/member1/d10_capability_probe.py

# 3) 两届不同专业真实多轮（清单 D10 要求）
python scripts/member1/d10_two_cohort_live.py

# 4) 意图评测：纯 Qwen vs Qwen+历史（清单 D9 要求）
python eval/run_intent_eval.py --live

# 5) 离线回归
python -m pytest -q
```

证据落盘位置：

| 命令 | 产物 |
| --- | --- |
| `qwen_env_doctor.py --live --json` | `artifacts/member1-agent-model/d09-env-doctor.json` |
| `d10_capability_probe.py` | `artifacts/member1-agent-model/d10-capability-probe.jsonl` |
| `d10_two_cohort_live.py` | `artifacts/live_final_2024_2025.json` |
| `eval/run_intent_eval.py --live` | `eval/results/baseline_ai.csv`、`eval/results/intent_by_curriculum.csv`、`eval/results/baseline_ai.meta.json` |

## 五、已知限制（不得隐去）

1. **PyMuPDF 是硬依赖**：`pymupdf==2.2` 会连带 `onnxruntime`、`numpy`、`pymupdf-layout` 等，
   体积较大。缺失时 `search_rules` 降级为"仅现成摘录"，并在正文标注"本轮未能检索"，
   **不得计为完整规则检索通过**。
2. **真实模型与 Mock 必须分开标注**：`intent.source`、`model`、`prompt_version`、
   `request_id` 逐轮落盘；证据里 `mock_turns` 必须为 0 才算真实验收。
3. **模拟与正式分离**：`SIMULATE_CHANGE` 只读，不写正式规划；模拟候选不得写成"已修/已通过"。
4. **未核验即未知**：缺开课教学班、先修关系或正式成绩时一律 `UNKNOWN`，不生成"无冲突正式课表"。
