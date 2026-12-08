# 真实 Qwen 调用记录

- 生成时间：2026-12-08T08:16:34.545361+00:00
- Prompt 版本：`pathpilot-intent-v1.2.7`（指纹 `1123ea1bd853`）
- 凭据：`.env`（已 gitignore），本文件不记录密钥

## 配置

| 项 | 值 |
| --- | --- |
| base_url | `https://dashscope.aliyuncs.com/compatible-mode/v1` |
| model | `qwen-plus` |
| api_key | `sk-w…（117 位）` |
| timeout | `30.0` |
| temperature | `0.0` |
| prompt_version | `pathpilot-intent-v1.2.7` |
| prompt_fingerprint | `1123ea1bd853` |

## 对话轮次（7/7 无错误，均耗时 5193 ms）

| # | 输入 | operation | status | 澄清原因 | 模型 | 耗时 ms | 错误 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 这学期尽量修 18 学分 | UPDATE_GOAL | ok | — | qwen-plus | 4997.6 | — |
| 2 | 不对，这学期必须修满 18 学分 | ADD_CONSTRAINT | ok | — | qwen-plus | 5022.6 | — |
| 3 | 最多别超过 22 学分 | ADD_CONSTRAINT | ok | — | qwen-plus | 5050.2 | — |
| 4 | 就把学分固定在 18 学分吧 | ADD_CONSTRAINT | ok | — | qwen-plus | 5292.0 | — |
| 5 | 这学期学分控制在 18 到 20 之间 | ADD_CONSTRAINT | ok | — | qwen-plus | 5433.9 | — |
| 6 | 取消学分限制 | REMOVE_CONSTRAINT | ok | — | qwen-plus | 5153.2 | — |
| 7 | 这学期最少 20 最多 10 学分 | CLARIFY | needs_clarification | invalid_credit_bounds | qwen-plus | 5399.8 | — |

## 约束与目标解析明细

| # | 输入 | goal | constraints | 澄清 |
| --- | --- | --- | --- | --- |
| 1 | 这学期尽量修 18 学分 | target_credits=18 | — | — |
| 2 | 不对，这学期必须修满 18 学分 | — | credit_bounds[add]: hard=True, min_credits=18, partial=True | — |
| 3 | 最多别超过 22 学分 | — | credit_bounds[add]: hard=True, max_credits=22, partial=True | — |
| 4 | 就把学分固定在 18 学分吧 | — | credit_bounds[add]: hard=True, min_credits=18, max_credits=18 | — |
| 5 | 这学期学分控制在 18 到 20 之间 | — | credit_bounds[add]: hard=True, min_credits=18, max_credits=20 | — |
| 6 | 取消学分限制 | — | credit_bounds[remove]: — | — |

## 证据文件

- `turns.jsonl`：每轮一条，含脱敏请求 messages、模型原话、模型名、Prompt 版本、耗时、错误码
- `errors.jsonl`：三个异常场景同上
- 密钥只以 `sk-w…（长度）` 形式出现，`.env` 已被 gitignore
