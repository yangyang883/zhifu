# D5 待定口头径 · 组员1 代裁单

> 来源：`docs/member1/D05.md` 第七节。四条原为"悬空项"（两边口径互相矛盾，或需后端改契约才能推进）。
> 为避免互相等待，组员1 按"不阻塞 D5、不制造静默数据丢失、不擅改 RC4"三条底线直接定，
> 组员3 只需追认或提出反例即可。**任何一条被推翻，都只影响对应的一行代码。**

---

## A. 换专业后长期偏好是否继续生效：按可携带性分层

**问题**：去重键含方案作用域（你的做法正确），但 D5 要求"换专业不删除偏好"。若一律按方案去重，
换完专业旧记录查不出来——记录还在却等于被删除，用户会认为系统忘了他刚说过的话。

**裁定**：

| 类别 | 键 | 换专业后 |
| --- | --- | --- |
| 作息类（与培养方案无因果关系） | `avoid_early_class` / `avoid_friday` / `free_weekday_afternoon` / `balanced_course_load` / `max_weekly_load` | **继续生效**，不需要用户重新声明 |
| 方案绑定型（依赖具体方案，如"这学期别排某门课"） | 暂不入表 | 记录保留，**不自动生效**，需在新方案下再确认一次 |

**你要做的**：去重键写成

```
(student_id, dedup_curriculum_component(key, curriculum_id), content)
```

`ai/memory_keys.py` 里的 `dedup_curriculum_component()` 返回：

- 可携带键 → 常量 `"*"`（常量名 `PORTABLE_CURRICULUM`）；
- 方案绑定键 + 有方案键 → 该方案键；
- 方案绑定键 + 无方案键 → `None`（**不要**退化成 `"*"`，那会把它错误放大成全局偏好，应转澄清）。

注意用 `"*"` 而不是 `NULL` 作占位：`NULL` 在唯一索引里互不相等，起不到去重作用。

**我没有给 `MemoryProposal` 加字段**：RC4 已冻结，加字段可能让你的 `extra=forbid` 解析器失败。
可携带性是"键的属性"，放在键表里比放在传输结构里更安全。

---

## B. `pending_memory` 的键位：v3 的 additive 可选键，不必等 RC5

**你要做的**：在 `ChatContext` 加一个可选键

```json
"pending_memory": { "memory_id": "...", "key": "avoid_early_class", "value": "true", "source": "user" }
```

缺省为 `null`。这是纯增量，不改任何既有语义，所以不需要等 RC5。

**AI 侧没有它时的行为是刻意设计的**："确认那条早八偏好"→ `CLARIFY + missing_field(memory_id)`。
确认失败比猜错 ID 删错记忆代价低得多。所以你不加键位，D5 也不算阻塞——只是确认类语句永远只能澄清。

`source` 取值：`user`（受信任入口显式声明，可确认并跨会话生效）/ `mock`（仅联调，停在 pending）。

---

## C. `source=mock` 不能 confirmed：设计正确，不是缺陷

**裁定**：`confirmed ⇒ source<>'mock'` 这条 DB 约束是对的，Mock 不该获得跨会话生效权。
D5"跨会话记忆生效"的验收路径**固定为 `source=user`**；普通 Mock 候选停在 `pending` 是预期行为，
**不计为验收失败**。我之前把它记成"契约侧问题 1"的表述作废——真正的问题是"给了 Mock 生效权"。

---

## D. 学业事实 `FACT_CHANNEL_PENDING`：阶段性降级，不改 `intent_type`

**裁定**：不动 `IntentOperation`。我试过新增 `DECLARE_FACT`，它会和 `PROFILE_SETUP` 共用 v3 落点，
破坏"操作 → intent_type 唯一"的断言，还波及冻结版 v1.1 的规格自检（一次炸 20 个测试），
而链路目前没人消费，代价与收益不匹配。

**当前形态**：`我 DS201 挂了` → 定位课程 → `FAILED / USER_DECLARED` 候选 + 如实澄清 + 记
`FACT_CHANNEL_PENDING`（已进 losses 白名单，所以 compat 仍判无损）。`我高数挂了` → 澄清问 `course_code`，
不猜代码、不先造候选。

**你接入时只改一行**：把 `ai/adapters/to_v3.py` 里追加 `FACT_CHANNEL_PENDING` 的那三行换成真实
entities 投影，其余不动。`FactClaim.status` / `source_type` 的枚举值已对齐 v3 的 `CompletionStatus` /
`CompletedSourceType`，不需要做值转换。

---

## 附：一条同源裁定（按 bug 对待，不是待定项）

限定窗口**不许静默丢弃**。"以后每次期末周都别排早八"被规范化成 `avoid_early_class=true` 之后，
`"期末周"` 只留在 `source_text` 原话里，不进去重键。因此：

- **确认界面必须展示 `source_text` 原话**，不能只显示"避开早八"——只显示后者就是过度概括；
- 若你要求把窗口纳入去重键（`avoid_early_class=true@exam_week`），这会改变 `content` 格式并让
  e2e 证据失效，属于一次成本明确的变更，请单独提，我按版本推进。

---

## 已交付状态

| 项 | 值 |
| --- | --- |
| 分支 | `feature/member1-d05-ai` |
| 基线 | D4 `5fc1a8f`（RC4 `d0a0d4f` 契约基线未变） |
| 全量测试 | **410 passed** |
| 兼容性 | `compat-d0a0d4f-d05.md`：**COMPATIBLE**（6 项全 PASS） |
| 跨会话 e2e | `artifacts/member1-d05/e2e-cross-session.md`：**6/6**，含声明→核对→去重→授权 |
