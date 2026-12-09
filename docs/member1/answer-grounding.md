# 学业助手答案的接地闸门（组员1）

## 0. 这份东西解决什么

`backend/app/academic_agent.py` 的答案由 qwen-plus 自由生成。它已有两道关口：

1. `references` / `recommendations` 白名单——引用编号、课程代码越界就重答一次，再不行抛 `E-SCHEMA-INVALID`；
2. `REVIEW_PROMPT` 的 LLM 段落核对——逐段判断"这句话有没有本轮证据"。

这两道都不管**正文里裸写的课程代码**。真实证据里就漏了一次。

## 1. 缺陷证据（不是构造样例）

`artifacts/member1-agent-model/qwen-evidence.json` → `evidence_allowlist_run[0]`，`case="direct"`，
provider_response_id `chatcmpl-52f62c6e-7964-91cb-90e0-57ca4caf2fdc`，qwen-plus，10587ms。

模型正确解释了交叉验证与留出法，然后在末尾自行补了一句：

> 如需结合你当前修读的《机器学习导论》（课程代码：CS428）中的具体实验设计或课件示例进一步说明，我也可以帮你定位相关内容。

`CS428` 不在本轮任何工具结果里，`evidence_ids` 为空（纯直答，没调工具），方案里也没有这门课。
`REVIEW_PROMPT` 没拦住——它是软判断，会漏。

## 2. 实现

`ai/grounding.py`：

- `course_codes(text)`：抽课程代码并归一。模式 `[A-Za-z]{2,4}-?\d{3}`，
  左边界只排字母数字下划线（让 `catalog-CMP330` 里的代码能抽出来），右边界排字母数字，
  所以 `ISO9001`、`GPT4`、`Python3`、`HTML5`、`B2B`、`v1.2.9`、`E-SCHEMA-INVALID`
  都不会被误当成课程代码。`CS-428` 归一成 `CS428`。
- `ground_answer(text, allowed_codes=...)`：段落多于一段时**删整段**（真实答案通常是
  「正文 + 补充建议」两段，补充建议正是模型爱编代码的地方）；只有一段时退化到**按句删**，
  避免一句话把整段正确解释丢掉。返回 `GroundedText(text, dropped_codes, withheld_blocks)`。
- `assert_course_grounded(...)`：零容忍入口，给测试与离线回放用，违规直接抛 `E-SCHEMA-INVALID`。

接入点（`backend/app/academic_agent.py`）：

- `Answer` 分支：`grounded = ground(choice.answer)` → 非空才送 `self.review(...)`；
  被删空的答案直接落到「暂时缺少能支持更具体回答的资料。」，不再浪费一次核对调用。
- `propose_action` 分支的附带说明同样先过闸门再送核对。

**顺序很关键：闸门在核对之前。** 被删掉的段落根本不会进入 `REVIEW_PROMPT`，
测试 `test_forged_course_code_is_cut_before_evidence_review` 直接断言了这一点。

## 3. 允许集合的口径

```
allowed = 本轮工具返回过的课程（tools.seen_courses）
        ∪ 用户原话里出现的代码
        ∪ 对话历史里出现过的代码
        ∪ 证据 JSON 文本里的代码
```

三处缺一不可：

- 工具返回的课程是主集合。`run_planner` 里候选课程已经走 `self.course()` 登记，
  Planner 返回的 `BDT102` 不会被误删。
- 用户自己说的代码不算杜撰（用户问「CS428 和 CS429 哪个难」，回答回显 `CS428` 合法）。
- 跨轮沿用合法（上一轮查过 `CMP330`，这一轮再提不能被当成编造）。

**刻意不加** `tools.courses`（方案全部课程）。加了会把"没查工具却给结论"一起放行，
那恰好违背 prompt 里「凡涉及本校课程先查工具」。宁可删得严一点。

## 4. 刻意不做的事

- **不校验学分数字**。用户自己会说"18 学分"，方案里也有"4.0 学分"，数字误报率太高。
- **不校验中文课名**。用户会说"《培养方案》""《学生手册》"，按书名号判断会大面积误伤。
- **不判断断言有没有证据**。这是 `REVIEW_PROMPT` 的活。本模块只管"这个代码本身是否真实出现在授权集合里"。
- **不改写保留段落**。删就是删，留下的文字逐字来自模型，便于事后比对。

分工一句话：闸门管**代码存在性**（确定性、零漏报），`REVIEW_PROMPT` 管**断言有据性**（软判断、可漏）。

## 5. 证据

| 文件 | 内容 |
|---|---|
| `artifacts/member1-agent-model/grounding-replay.json` | 同一段真实 qwen-plus 输出，raw 含 `CS428`，闸门删 1 段、正文完整保留 |
| `artifacts/member1-agent-model/grounding-probe.json` | 闸门上线后重跑同一问题的真实输出：`raw_codes=[]`、`dropped=[]`、零误伤 |
| `scripts/member1/grounding_replay.py` | 回放脚本，不调模型，可离线复跑 |

回放结果（`grounding-replay.json` 摘要）：

```
raw codes    : ['CS428']
dropped      : ['CS428']   withheld_blocks: 1
grounded tail: ……但它在静态、独立同分布（i.i.d.）假设下，是比单次留出法更稳健、
               更被广泛接受的模型选择与评估策略。
```

末尾那句「如需结合你当前修读的《机器学习导论》（课程代码：CS428）……」整段消失，前面的解释逐字保留。

## 6. 测试

- `tests/test_answer_grounding.py`（17 项）：删段、句子级退化、工具代码保留、用户原话允许、
  `CS-428` 归一、`catalog-CMP330` 抽取、8 类非课程记号不误报、全删空、`assert_course_grounded` 抛错。
- `tests/test_academic_agent.py` 追加 2 项端到端：伪造代码被删且不进核对模型；工具返回的代码不被误删。
- 全量 **578 passed**（member5 agent 分支 543 + D6 16 + 本模块 19）。

## 7. 与 D6 的关系

`ai/explain.py`（D6）处理**规划结果 → 文字解释**，输入是结构化 `PlanningResultPayload`，
接地靠模板填空 + `verify_grounding` 复核。
本模块处理**自由回答 → 可用文字**，输入是不可控的自然语言，
接地靠允许集合比对 + 删段。

两者共用同一条原则：**"模型写错就删掉/报错"，不是"提示模型别写错"。**
`assert_course_grounded` 与 `assert_grounded` 一样，都是留给外部模型介入时的闸门。
