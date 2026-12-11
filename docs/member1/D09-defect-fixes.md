# D09 缺陷修复交付（组员1 · 最终开发收口）

对应组员3 的八条技术决策。本文件只写「改了什么、为什么这样改、证据在哪」，
不重复 D06/D08 的设计说明。

## 0. 分支与合入范围

- 分支：`feature/member1-d09-integration-fixes`
- 基线：`1c0f6ba`（D08 分支头，含证据编号条件化、三层接地语义、显式学分区间）
- 建议合入方式：在组员3 的集成基线上按顺序合入 `31826fe`、`1c0f6ba`、本分支提交；
  本分支未改写任何既有提交，也未触碰 `backend/app/native_runtime.py`。

## 1. 八条决策与落地位置

| 决策 | 落地位置 | 说明 |
| --- | --- | --- |
| 1. Native 三层接线由组员3 负责 | `ai/grounding.py`（未改语义） | 只做接口稳定：三参数签名 + `tests/ai/test_grounding_wiring_contract.py` 锁住接线前提；本次未改 `native_runtime` |
| 2. 编号错误关联事实继续修复 | `ai/factcheck.py`、`ai/prompts/academic_agent.py`、`backend/app/academic_agent.py`、`backend/app/agent_tools.py` | 模型侧只加"一段多事实各自标注"的使用规范；后端加确定性核验（学分/课名/类别/学籍/编号归属），不扩大白名单 |
| 3. 模拟学籍推理越界（P0） | `ai/factcheck.py::_status_conflict`、`agent_tools.run_planner` | 方案候选与情景候选统一进 `candidate_courses`；对它们做"已修/已通过/已获得"断言即 P0，删句并给限制说明 |
| 4. 「下学期想…」默认当前规划 | `ai/memory_keys.py`、`ai/intent_parser.py::apply_memory_scope` | 只有明确长期表达或明确记忆请求才给 `long_term`；否则 `memory` 不生成、`long_term` 约束降为 `current_plan`，调整写进 `last_resolution_notes` |
| 5. 工具不可用不整轮降级 | `backend/app/academic_agent.py::unavailable_note` | 继续回答一般知识；后端确定性追加"本轮未能获取：<工具>（<事实类别>）"，不交给模型自觉 |
| 6. D6 解释与回答独立 | `tests/test_d09_explanation_separation.py` | 结构上 `GroundedExplanation` 无 `message`/`answer` 字段；回答合成路径不 import 解释模块 |
| 7. 统一测试账户与配置 | `scripts/member1/qwen_env_doctor.py` | 只输出密钥指纹；`Arrearage` 单独归类；`--peer` 比对两边自检结果，密钥不上群、不进 Git |
| 8. 不新增产品功能 | 全量 diff | 只改判据与提示词，无新工具、新接口、新页面 |

## 2. 决策 2：编号合法但事实对不上

`ai/factcheck.py` 新增 `revise(text, TurnFacts) -> FactReport`，逐句四条判据 + 一条归属判据：

| 判据 | 触发条件 | 处置 |
| --- | --- | --- |
| `credit` | 代码**紧邻**（前 14 字符）的学分数字与已核验学分不符，且不等于同句合计 | 删句 |
| `name` | 整句只有一个代码，`《课名》` 与该代码的官方课名不一致 | 删句 |
| `category` | 官方类别明确含"必修/选修/限选/任选"，正文写了相反那一类 | 删句 |
| `status` | 已修/已通过断言，但本轮学籍记录（**已读全**）里没有该课的已通过记录，或该课在修 | 删句 |
| `citation` | 句子引用了编号，但该编号直接支撑的课程不含本句课程（或该编号是规则条文摘录） | **只删标记，不删句** |

为什么 `citation` 只删标记：编码编号合法、句子事实又被上面四条判据核验过，删句会带走正确内容；
而删掉一个不支撑该事实的编号不会掩盖编造——编造由代码/数字/状态判据兜。
这与方案 a 不冲突：方案 a 拒绝的是**非法/越界编号**，仍在 `ai/agent_protocol.py` 严格报错，本模块不碰。

刻意的保守：字段缺失（`credits is None`、类别只有"专业课程"、学籍只读到第一页）一律跳过——
未知不等于假。边界见 `ai/factcheck.LIMITATIONS`。

模型侧只加两条使用规范（`ai/prompts/academic_agent.py`、`backend/app/academic_agent.py::PROMPT`）：
一段多事实要各自标注、不得用目录命中编号支撑该课学分/类别/先修/开课时间。

## 3. 决策 3（P0）：模拟 ≠ 学籍

- `agent_tools.run_planner` 把 `plan_candidates[*].course_codes` 全部记入 `candidate_courses`；
- `student_records` 只把 `source_type == "VERIFIED"` 的已通过进 `passed`，`USER_DECLARED` 单独进 `declared`（回显用户自述不算违规），`IN_PROGRESS` 单独记；
- 对 `candidate_courses` 做"已修/已通过/已完成/已获得"断言 → `simulated` 违规，删除该句，
  `FactReport.p0 == True`，日志按 `log.error` 记录，回答附限制说明：
  「模拟或候选课程不代表你已修过、已通过，相关表述已删除」。

真实模型复验（见 §6）显示：改为明确"帮我模拟"后，模型自己就标注了 模拟/UNKNOWN，
闸门未触发；闸门仍在，用于兜住"模型把候选写成学籍"的退化。

## 4. 决策 4：作用域只按用户原话定

`ai/memory_keys.py` 新增 `LONG_TERM_CUES`、`has_long_term_cue()`、`memory_scope_for()`；
`IntentParser.apply_memory_scope()` 在 qwen 路径上做三件事：

1. 无长期表达 → 丢弃 `memory` 提案（不进长期记忆候选）；
2. `constraints[*].scope == "long_term"` → 降为 `current_plan`，备注写进 `last_resolution_notes`；
3. 确认/删除记忆（`CONFIRM_MEMORY`/`DELETE_MEMORY`）不动——那里 `memory` 是"目标是哪一条"。

mock 表不经过闸门：它是人工写死的意图样例，作用域即预期；缺陷来源是真实模型输出。

## 5. 决策 5：工具不可用

`TOOL_FACTS` 把每个工具映射到它本该提供的官方事实类别；本轮任何工具返回
`{"available": false}` 或 `{"error": ...}`，最终回答后追加：

> （本轮未能获取：credit_audit（毕业学分审核结论）。相关官方结论未经核验，以上只是一般性说明。）

一般学科知识正文照常保留；不整轮降级、不改成澄清。

## 6. 决策 7：统一配置与 Arrearage

```bash
python scripts/member1/qwen_env_doctor.py --live --json   # 本机自检
python scripts/member1/qwen_env_doctor.py --peer other.json  # 与对方自检比对
```

输出只含 `sha256(api_key)[:12]`、长度、是否 `sk-` 前缀，**不含密钥**；落盘
`artifacts/member1-agent-model/d09-env-doctor.json`。

本机结果（2026-12-10）：`status=200 class=OK`，`base_url=…/compatible-mode/v1`、`model=qwen-plus`。
`Arrearage` 被单独归为账户侧问题（资源包/余额/子账号额度），与代码无关；其余失败分别归为
`BAD_KEY(401)` / `FORBIDDEN(403)` / `BAD_MODEL_OR_ENDPOINT(404)` / `RATE_LIMIT(429)` / `NETWORK`。
两边对齐步骤见 `docs/member1/D09-env-alignment.md`。

## 7. 真实模型复验（qwen-plus）

`python scripts/member1/d09_defect_probe.py` → `artifacts/member1-agent-model/d09-defect-probe.jsonl`

| 场景 | 结果 | 证据 |
| --- | --- | --- |
| 「下学期想修 12 到 16 学分，最好别排早八」 | PASS：`memory=None`，约束 `current_plan`，`credit_range` 保留 | `d09-defect-probe.jsonl` 第 1 条 |
| 「以后每学期都别给我排早八」 | PASS：`memory` 提案 `avoid_early_class=true`，`long_term` | 第 2 条 |
| 「BDT208 多少学分」 | PASS：模型答 2 学分且保留；同轮把幻觉代码 `BDT205` 删掉（日志 `ungrounded=['BDT205']`） | 第 3 条 |
| 「帮我模拟一下：下学期只修 10 学分…」 | PASS：回答标注"模拟结果显示…UNKNOWN"，无完成类断言 | 第 4 条（`--only gate` 复跑） |

## 8. 测试

- 新增 65 项：`tests/ai/test_factcheck.py`(28)、`tests/test_d09_memory_scope.py`(16)、
  `tests/test_d09_agent_fact_gate.py`(5)、`tests/test_d09_explanation_separation.py`(4)、
  `tests/ai/test_grounding_wiring_contract.py`(7)、`tests/test_d09_env_doctor.py`(6)
- 全量：`679 passed`（本分支，`XueYeGuiHua - 02/.venvs/rc3`）
- 本分支未改 `backend/app/native_runtime.py`，与组员3 的接线工作不冲突。
