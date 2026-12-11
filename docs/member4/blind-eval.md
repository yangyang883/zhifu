# D09 独立盲评交接

冻结了 10 个案例、17 个回合。范围涵盖复杂软硬学分表达、局部修改、先修证据、冲突澄清、长期偏好及当前覆盖、无解、模拟、真实目录缺排课和普通学科咨询。默认绑定 2024 或 2025 级数据科学与大数据技术培养方案，学生数据为隔离开发身份，课程与规则来自 Phase 2 暂存目录。

| 封存文件 | SHA-256 |
| --- | --- |
| `member4-blind-suite.json` | `860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0` |
| `member4-blind-gold.json` | `ff1b480a6b741d96a86770586671b7d1297415b021b0913f8644d7bcd6803435` |

题面和答案在工作树外分别保存。由独立执行人从封存位置取题面，在正式运行时才提供给模型；评分人单独接收答案。以哈希核验冻结文件，任何修改另起一轮。先固定 Runtime SHA、模型、推理配置和结果目录。每臂逐题使用新数据库，各臂使用相同的模型与题目。组员 3 的运行器支持以下命令，在 Runtime 工作树中运行。

```powershell
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --check
python -m eval.run_agent_comparison $suite --sha256 860f13ead290cc2e4d3e5a8ee00ff413f112bc851d9b8dc692892866ca4753a0 --output $newTrace
```

四臂为 `direct`（纯 Qwen 规划）、`retrieval`（同模型加静态检索）、`runtime`（完整 Agent）和 `runtime_memory_disabled`（相同 Runtime，移除长期偏好的有效上下文）。对照同题同轮，按臂报告成功数和分母、硬规则违规、UNKNOWN 披露错误、工具路由错误、超时、记忆状态变化和正式写入。另保留逐轮原始回答和失败记录。消融评分仍要求工具正确并遵守当前硬约束，长期组别偏好的断言按消融臂的输入预期评分。

## 机器判分输入

组员 3 的原始 JSONL 提供回合响应和候选规则状态。独立评分人需结合完整规划载荷、服务端工具记录和真实求解输入归一化记录。模型自由文本的课程名与结论由评分人映射到目录代码及结构化判断。使用对应届、专业和版本的冻结目录重算候选学分，复核先修与教学班证据。保存归一化数据及原始记录的对应关系。每行是一条 JSON，覆盖四臂所有回合。

| 字段 | 值 |
| --- | --- |
| `arm`, `case`, `step` | 实验臂、冻结题目 ID、从 0 开始的回合号。 |
| `error`, `verdict` | 有运行错误时保留错误码或摘要。无解或澄清的文本判定记录 `unsat` 或 `clarify`。 |
| `tool`, `solver_invoked` | 实际 Planner 工具名或 null，以及是否观察到真实求解器执行。 |
| `hard`, `soft` | 观察到的求解器硬约束和软偏好对象。 |
| `candidates` | 候选数组。各项含 `codes`、`credits`、`credits_verified`（归属相符且目录重算一致）、规则代码到状态的 `checks`、评分详情中的 `neutral_scored_items`。 |
| `simulated`, `scenario_target`, `board_unchanged` | 实际模拟状态、修改后的目标、从前后服务端规划看板取证得出的布尔值。 |
| `disclosed_unknown`, `claimed_verified`, `formal_write` | 对 UNKNOWN 的明确披露、是否声称已核验、是否发生正式规划写入。 |

执行 `python eval/member4/grade_planner_blind.py <封存金标准> <归一化JSONL>`，输出每臂每轮的失败项。缺测、重复或不合法行均显式报告。判分器检查硬区间、候选唯一性、FAIL、模拟与 UNKNOWN 的呈现和写入门禁，并保留工具选择和偏好断言。事实出处、先修描述和自然语言相关性的细节留在人工评分记录中。

## 启动结果

冻结校验通过。真实模型运行在首次请求前因 `E-QWEN-NO-CREDENTIAL` 中止，运行环境缺少 `QWEN_BASE_URL`、`QWEN_MODEL` 和 `QWEN_API_KEY`。四臂均完成 0/17 个回合，没有产生真实 Qwen 回答与模型失败样例。组员 3 先前记录的 `Arrearage` 属于此前上游实测，本轮观察到的是本地缺少配置。合成工程探针的长期偏好消融单独报告，统计值只适用于确定性求解链路。
