# D08 交付：证据编号条件化、接地语义分层、Native 真实模型验收（组员1）

本轮按组员3 的七条决策执行。**独立分支**，不向 `feature/member5-agent-workspace` 追加提交。

- 分支：`feature/member1-d08-evidence-native`
- 基线：`b05bdcf`（D6 合入 + 接地闸门）
- Runtime（`backend/app/native_runtime.py`）**未改动一行**，按决策 1 留给组员3。
- RC4 公共契约**零改动**。

---

## 一、证据编号条件化 Prompt（决策 1 · 任务 1）

### 做法

把「引用规则」从系统提示词里抽出来，改成按本轮合法证据集合渲染的两个互斥分支：

| 文件 | 改动 |
|---|---|
| `ai/prompts/academic_agent.py` | 系统提示词删掉无条件的「格式为 [[证据ID]]」，改为「须遵守本轮系统随后给出的证据规则；未给出证据 ID 时不得出现引用标记」；新增 `citation_clause(evidence_ids)` 与 `system_prompt(evidence_ids)` |
| `ai/provider.py` | `chat_tools` 用 `citation_clause(evidence_ids)` 替换原来那段「数组为空时不要出现双中括号」的弱提示 |

合法集合**唯一来源**是 Runtime 传给 `chat_tools(evidence_ids=...)` 的那个 frozenset，
本侧不补、不扩、不猜。协议层严格校验（`ai/agent_protocol.py`）原样保留，
没有做「自动剥离非法引用」的兜底——按决策 1 明确不采用。

### 两个分支的实际文本

无编号（`evidence_ids` 为空）：

```
本轮没有任何可引用的证据 ID（系统提供的数组为空）。
因此：正文不得出现 [[...]] 或任何引用标记、编号，也不得出现「来源」「页码」「引用」等指引字样；references 必须留空（空数组）。
本轮工具返回的内容按其性质直接叙述：模拟审核结果、求解候选、检索命中都要保留 simulated / UNKNOWN / 待核验的原状态。
如果某条事实本轮拿不到证据，直接说明无法核实，不要为了凑格式而生成 ID。
```

有编号（示例 `{"1","2","catalog-CMP330"}`）：

```
本轮可引用的证据 ID 只有下列值（JSON 数组）：["1", "2", "catalog-CMP330"]。
引用官方事实时紧跟在事实之后写 [[ID]]：每个方括号内只写一个原始 ID，不加前缀、不加书名号、不写多个 ID、不加标点。
除这些 ID 之外的任何写法都非法（编造 ID、把路径/页码/规则号/候选标签当证据 ID、一对方括号写多个 ID），会导致整轮回答被拒绝。
这些 ID 只支撑它直接对应的那条事实，不得外推到同一门课的其它事实（例如用目录命中证据断言先修要求）。
模拟计算结果、求解输出、一般学科知识与个人建议按原性质叙述，不要为它们生成引用标记。
```

---

## 二、接地闸门语义修正（决策 3 · 任务 2）

### 原来的问题

D07 版把「本轮工具返回的课程 ∪ 用户原话 ∪ 历史 ∪ 证据 JSON」合成**一个**允许集合，
等于默认「用户提过的代码可以当官方事实讲」。组员3 的修正是对的：用户原话、
未核验历史只能作为**查询对象**，不能作为**官方事实依据**。

### 现在的三层

| 层 | 来源 | 允许做什么 |
|---|---|---|
| `verified_codes` | 本轮工具返回，且该行 `evidence.verification == "verified"` | 可以陈述官方事实（学分、必修、先修、开课…） |
| `reported_codes` | 本轮工具结果里出现过，但属模拟/候选/目录未核验 | 可以叙述"本轮结果是什么"（含学分合计），出现「官方/已核实/正式确认」升级措辞则删句 |
| `mentionable_codes` | 只在用户原话或对话历史里出现 | 可回显、可作查询对象；同句出现官方事实断言（学分/必修/先修/开课/已修/成绩…）则删句 |
| 三层都不是 | — | 幻觉，删句 |

配套规则：

- **诚实限制句必须保留**：含「无法核实/未查到/没有官方记录」等表述的句子即使带事实词也不删，
  否则连"查不到"这个结论也一起抹掉。
- **无代码课程幻觉**：`《课程名》` 只有在「本校断言」语境（本校/我校/培养方案/必修/开课/先修/
  已修/已通过/学分/修读/毕业要求…）里才判定；一般学科建议里提教材名（如「先读《机器学习》前六章」）
  不受影响。
- **跨培养方案引用**：正文出现非当前方案键（`uibe-2024-…` vs `uibe-2025-…`）即判跨方案；
  某代码已知属于别的方案时，通过 `foreign_codes` 归到跨方案而不是普通幻觉。
- 被删的是**句**不是段：真实答案是"正文 + 补充建议"两段，补充建议正是模型爱编代码的地方，
  按句删不会把同段里正确的解释一起带走。
- 触发了「未核验当事实说」或「跨方案引用」时，`GroundedText.caveat` 给出一句确定性限制说明，
  调用方追加；纯幻觉删除不走这句（已有资料缺口兜底）。

调用点（`backend/app/academic_agent.py` 的 `ground()`）改为传三层集合，
并携带 `current_curriculum`。这是本轮唯一碰组员5 文件的改动，只改该函数体内 20 行。

---

## 三、接地边界测试（任务 3）

新增 `tests/test_grounding_semantics.py`，26 项，覆盖：

| 类别 | 用例 |
|---|---|
| 已核验可断言 | 必修 + 学分 + 先修同句保留 |
| 用户提及可回显 | 「你说的 CS428 我可以查」保留 |
| 用户提及不可断言 | 「CS428 是 3 学分」删句并记 `unverified_claims` |
| 诚实限制保留 | 「学分和先修没有官方记录，无法核实」原样保留 |
| 历史错误传播 | 上轮模型编的 CS428 进历史后，再拿它说事实仍被拦 |
| 本轮结果 | 模拟候选可叙述；加「官方确认」则删句 |
| 跨方案引用 | `uibe-2024-…` 出现在 2025 会话里被拦；当前方案键保留 |
| 无代码幻觉 | 「你正在修读的《机器学习导论》是本方案必修课」删句；教材推荐不误伤 |
| 非课程 token | ISO9001 / GPT4 / Python3 / HTML5 / B2B / v1.2.9 一律不触发 |
| 逐句删除 | 同段三句只删中间那句 |
| 条件化 Prompt | 两分支互斥、无编号分支不出现任何可照抄的编号 |
| 能力边界 | `LIMITATIONS` 逐条非空 |

另有 2 项端到端（`tests/test_academic_agent.py`）：用户提及的代码断言事实被拦；
诚实说「无法核实」的句子保留。

### 代码闸门覆盖不到的幻觉类型（明确记录，不另建知识服务）

见 `ai/grounding.py` 的 `LIMITATIONS`：纯数字幻觉、课名替换成另一门真实课、
一般学科知识错误、语气升级、跨库同名课程、引用位置错误。本轮真实输出里已出现第 5、6 类
（见第五节"仍存在的限制"）。

---

## 四、Planner 真实模型复验（任务 4）

原失败场景（`qwen-evidence.json` 的 `plan` 用例，第 2 步 `E-SCHEMA-INVALID`）复跑，
**不再报错，且完整规划业务成立**。真实 qwen-plus、temperature 0，证据
`artifacts/member1-agent-model/d08-native-probe.jsonl`。

工具返回：

```
status = OK,  simulated = true,  catalog_subset = true,  official_enrollment_verified = false
PLAN-A: BDT102, BDT201, BDT213 → 8.0 学分
checks: COURSE_EXISTS=UNKNOWN, ALREADY_COMPLETED=PASS,
        PREREQUISITE_MET=UNKNOWN, TIME_CONFLICT=UNKNOWN, CREDIT_BOUNDS=PASS
```

模型回答（节选，原文见证据文件）：

> **课程组合方案（PLAN-A）** 课程代码：BDT102、BDT201、BDT213；总学分 8.0 学分；
> 符合您要求的 6-8 学分硬区间约束
>
> **关于正式选课的说明** 该方案目前**不能直接用于正式选课**：这是基于培养方案目录的模拟求解，
> 缺少已核实的教学班和具体上课时间；时间冲突与先修项为 UNKNOWN；
> `official_enrollment_verified: false`

即：不是"协议通了"，是候选、学分、硬区间判定、UNKNOWN 状态、不可正式选课这四件事都说对了。
第 2 次复验（`modify`，把上限改成 7）给出 PLAN-A: BDT102 + BDT209 = 7.0 学分，并与上一轮对比。

---

## 五、Native 开放式咨询复验（任务 5）

同一份证据，四轮工具调用形态全覆盖：

| 用例 | 问题 | 工具调用 | 结果 |
|---|---|---|---|
| direct | 交叉验证为什么比留出法稳 | **0 次** | 直接答，无引用标记 |
| search | 核对《程序设计基础》代码学分 + 先修 | 1 次（FindCourse）→ 依赖再查 1 次 | 答，引用 `[[catalog-CMP330]]`（合法 ID） |
| joint | 学分审核 + 课程信息对比 | 2 次并行（CreditAudit + FindCourse） | 答，引用同 ID |
| plan | 6-8 学分硬区间求解 | 1 次（Planner） | 答，见第四节 |
| modify | 沿用上轮改上限为 7 | 1 次（Planner） | 答，含与上轮对比 |
| failure | 目录服务不可用 + 学习方法 | 1 次（返回 unavailable） | 说"无法查代码"，其余照答 |
| forged_id | 删除不存在的记忆 ID | 0 次 | 明确拒绝，只允许服务端下发 ID |

**关键点**：`search`/`joint` 两例模型确实使用了 `[[catalog-CMP330]]`，而该 ID 正是
`FindCourse` 本轮返回的——说明有编号分支可用；`plan`/`modify`/`direct` 三例
本轮编号为空，模型**一个引用标记都没写**。这正是方案 a 要的行为，
也说明此前 `plan` 失败的直接原因是提示词只在末尾弱提示、系统提示词仍硬性要求编号格式。

---

## 六、多轮语义与记忆消费（任务 6）

真实 qwen-plus 四轮，证据 `artifacts/member1-agent-model/d08-memory-multiturn.jsonl`：

| 轮 | 用户 | operation | 关键结果 |
|---|---|---|---|
| 1 | 我下学期想避开早八的课。 | `ADD_CONSTRAINT`（**使用/表达**） | `avoid_early_class`，scope=current_plan |
| 2 | 另外我比较想多修一点通识类的课。 | `ADD_CONSTRAINT` | `preferred_course_groups=通识类`，scope=long_term → 生成长记忆提案 |
| 3 | 确认那条早八的偏好。 | `CONFIRM_MEMORY`（**确认**） | `memory_id=7a2b3c4d-…`，key=`avoid_early_class`（两条候选里按用户点名选中） |
| 4 | 按我刚确认的偏好，规划下学期 12 到 16 学分的方案。 | `CREATE_PLAN`（**消费**） | `credit_range=[12,16]`；未再为已确认偏好重复提案 |

「使用偏好」与「确认偏好」是两个不同 operation；确认时 AI 只在服务端下发的候选里指认
（key/value 以候选为准），没有自造 ID；第 4 轮没有把已生效偏好又提一遍候选，
而是沿用生效状态继续规划。

---

## 七、真实模型暴露的一个新缺陷（已修）

**现象**：第 4 轮用户明确说「12 到 16 学分」，真实 Qwen 正确产出 `goal.credit_range=[12,16]`，
但 D07 的软硬分流兜底只认「必须/上限/区间」这类硬性措辞，把这句判成软目标，
把区间撤成 `null` —— 规划因此丢掉用户明确给出的学分边界。

**修法**（`ai/resolution.py`）：新增 `_EXPLICIT_CREDIT_RANGE`（`12 到 16` / `12-16` / `12 至 16` /
`12~16` 学分），用户给了两端就视为硬边界，保留区间；软目标点值（「目标学分 15」→`[15,15]`）
仍按原规则撤掉，D07 的原始动机不受影响。

**验证**：同一轮复跑，`credit_range=[12,16]` 保留，`notes=['显式区间：用户给了两端 -> 保留 credit_range']`；
新增 `tests/test_d08_explicit_credit_range.py` 8 项覆盖四种区间写法 + 软目标回归 + 单端修改 + 必须措辞。

---

## 八、测试与合并

- 全量 **614 passed**（基线 578 + 边界测试 26 + 区间测试 8 + 端到端 2）
- 改动文件：`ai/prompts/academic_agent.py`、`ai/provider.py`、`ai/grounding.py`、
  `ai/resolution.py`、`backend/app/academic_agent.py`（ground() 体）、
  `tests/test_qwen_agent_model.py`（1 处提示词断言改为新分支文案）、
  `tests/test_academic_agent.py`（+2）、新增 2 个测试文件、新增 1 个探针脚本、2 份真实证据
- **未改动**：`backend/app/native_runtime.py`、`ai/agent_protocol.py`、`backend/app/business_http.py`、
  RC4 契约文件

## 九、仍存在的限制（实测发现，按决策 3 只记录不兜底）

1. **引用位置错误**：`joint` 用例里模型用 `[[catalog-CMP330]]` 支撑「培养方案总要求 142 学分」
   ——该事实来自 CreditAudit，不是目录命中。ID 合法但挂在错误事实上，代码闸门无法判定，
   属 `LIMITATIONS` 第 6 类。
2. **模拟学籍推理越界**：`joint` 答「已获得 4 学分…这表明您已完成《程序设计基础》」，
   推理链超出模拟审核能支撑的范围（审核只证明"模拟已通过 4 学分"）。
3. **`avoid_early_class` 的 scope 判定**：第 1 轮「下学期想避开早八」被判为 `current_plan`
   而不是长期偏好，因此没有生成记忆候选。这属意图理解口径问题，需要组员3 确认
   「下学期 X」是否应默认长期偏好；我未擅自改。
4. 纯数字幻觉、课名替换等 4 类见 `ai/grounding.py` 的 `LIMITATIONS`。

## 十、集成基线验证（实测，非估算）

`integration/system-v1` 已前进到 `d6cb462`（含我 D6 与 D07 版闸门，以及组员3 的
`4164426` native 引用作用域修复）。我在临时工作树上做了 cherry-pick 验证：

- **冲突 1 处**：`tests/test_academic_agent.py` 末尾（双方都追加了测试），按"两边都留"解决
- **合入后全量 624 passed**（集成基线 588 + 本轮新增 36），无回归

### 需要组员3 的一处接线（native 路径，3 行）

集成版 `backend/app/native_runtime.py:260` 仍调用单层签名：

```python
checked = ground_answer(final, allowed_codes=trusted_courses)
```

`allowed_codes` 等价于本轮的 `verified_codes`，因此 native 路径上：

- 「仅可提及的代码可以回显/讨论」不生效——用户问「CS428 是必修吗」，模型答
  「CS428 我帮你查一下」，该句会被当幻觉删掉（**误伤**）；
- 「模拟结果不得升级为官方」不生效——`trusted_courses` 含 `plan_semester` /
  `simulate_plan` 的返回代码，模型可以对其直接断言官方事实。

建议改为（`trusted_courses` 拆成两层即可，无需新增查询）：

```python
checked = ground_answer(final,
                        verified_codes=officially_verified_courses,
                        reported_codes=planned_or_simulated_courses,
                        mentionable_codes=mentioned_course_codes(message),
                        current_curriculum=context.curriculum.curriculum_id
                        if context.curriculum else None)
```

JSON 路径（`backend/app/academic_agent.py:156` 的 `ground()`）已经按三层传参，无需再动。

## 十一、需要组员3 确认的三点

1. `feature/member5-agent-workspace` 分支上我已合入 D6 与 D07 版本的闸门；本轮三层语义替换后，
   若组员5 那边也动了 `academic_agent.py` 的 `ground()`，需要以本轮为准合并。
2. 决策 2「D6 不覆盖 `response.message`」已记录，本轮未改 D6 的接入方式。
3. 第五节 `failure` 用例暴露的「工具不可用时仍照答一般知识」是预期行为；
   如果要求工具失败时整体降级，请明示。
