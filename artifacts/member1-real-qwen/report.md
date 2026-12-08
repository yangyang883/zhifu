# 真实 Qwen 调用记录

- 生成时间：2026-12-08T06:26:46.291358+00:00
- Prompt 版本：`pathpilot-intent-v1.2.6`（指纹 `6af42ce1f362`）
- 凭据：`.env`（已 gitignore），本文件不记录密钥

## 配置

| 项 | 值 |
| --- | --- |
| base_url | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| model | `qwen-plus` |
| api_key | `sk-w…（117 位）` |
| timeout | `30.0` |
| temperature | `0.0` |
| prompt_version | `pathpilot-intent-v1.2.6` |
| prompt_fingerprint | `6af42ce1f362` |

## 对话轮次（8/8 无错误，均耗时 5552 ms）

| # | 输入 | operation | status | 澄清原因 | 模型 | 耗时 ms | 错误 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 我们专业大二下要修哪些课 | CLARIFY | needs_clarification | ambiguous_course_reference | qwen-plus | 5715.1 | — |
| 2 | 以后都尽量别给我排早八 | ADD_CONSTRAINT | ok | — | qwen-plus | 5300.8 | — |
| 3 | 这周先别排早八 | ADD_CONSTRAINT | ok | — | qwen-plus | 4729.0 | — |
| 4 | 确认这条早八偏好 | CONFIRM_MEMORY | ok | — | qwen-plus | 6237.1 | — |
| 5 | 换成2025级数据科学 | SWITCH_CURRICULUM | ok | — | qwen-plus | 4598.3 | — |
| 6 | 我 DS201 挂了 | CLARIFY | needs_clarification | fact_channel_pending | qwen-plus | 7264.7 | — |
| 7 | 早八和周五都不行 | ADD_CONSTRAINT | ok | — | qwen-plus | 5441.3 | — |
| 8 | 把那条早八偏好删掉 | CLARIFY | needs_clarification | missing_field | qwen-plus | 5126.0 | — |

## 异常联调

| 场景 | 期望 | 实际 | 符合 | 耗时 ms |
| --- | --- | --- | --- | --- |
| 异常场景：超时（期望 E-QWEN-TIMEOUT） | E-QWEN-TIMEOUT | E-QWEN-TIMEOUT | 是 | 24.5 |
| 异常场景：无效 Key（期望 E-QWEN-HTTP） | E-QWEN-HTTP | E-QWEN-HTTP | 是 | 290.1 |
| 异常场景：不存在的模型（期望 E-QWEN-HTTP） | E-QWEN-HTTP | E-QWEN-HTTP | 是 | 272.9 |

异常场景符合预期：3/3

## 证据文件

- `turns.jsonl`：每轮一条，含脱敏请求 messages、模型原话、模型名、Prompt 版本、耗时、错误码
- `errors.jsonl`：三个异常场景同上
- 密钥只以 `sk-w…（长度）` 形式出现，`.env` 已被 gitignore
