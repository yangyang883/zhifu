# D5 收口完成 + 四条悬空口径我代裁了

分支 `feature/member1-d05-ai` 已推送：`1a53227`（按你三条口径收口）、`037ff3d`（四条悬空口径代裁 + 文档）。

## 0. 先纠正我自己

上一轮我查 `codex/member3-d04` 报"远端不存在"，是我的错——那次 GitHub API 大概率被限流，我据此下了结论。你给的 `8f33a925bb47b557f05091565b6dc97f30f7ba6d` 我在原仓库核实过，逐字一致。那条判断作废。

## 1. 按你三条口径改掉的三处（其中两处是我自己的 bug）

**(1) 长期偏好从来没产出过 memory 提案**

"以后都尽量别给我排早八"的实际输出是 `constraints:[{key, action, params:{}, scope:long_term}]`，`memory` 恒为 `None`。`params` 是空的，你拿不到 `value`，按"规范化偏好键值"去重时键里只剩 key 和 action。现在会同时产出
`MemoryProposal(key, value, scope=long_term, confirm_required, source_text)`。

**(2) memory_id 被我写死在样例表里**

`d03_intents.json` 把"确认这条早八偏好"的 ID 硬编码成 `mem-avoid-early-001`——真实链路里模型不可能猜出这个值。已移除，新增 `TurnContext.pending_memory`：ID 由你建完候选后下发，AI 只负责指认并核对 key（"删掉那条周五偏好"不会误删待确认的早八）。

同一处还有个更麻烦的：那条 `value` 写的是 `"长期避开早八"`，与规范值 `true` 不一致。同一条偏好两种写法，**按 `key=value` 去重必然分裂成两条**，正好违反你第 3 条。已统一为 `true`。

**(3) 学业事实**

`FactClaim` 的枚举值直接对齐 v3 的 `CompletionStatus` / `CompletedSourceType`，你接的时候不用做值转换：

- "我 DS201 挂了" → 定位课程 → `FAILED / USER_DECLARED` 候选 + 如实澄清 + 记 `FACT_CHANNEL_PENDING`
- "我高数挂了" → 澄清问 `course_code`，不猜代码、不先造候选
- "换成2025级数据科学，以前修的学分还算吗" → 判为提问，不产事实

一个取舍要说明：我先试过新增 `DECLARE_FACT` 操作，它会和 `PROFILE_SETUP` 共用 v3 落点，破坏"操作 → intent_type 唯一"的断言，还波及冻结版 v1.1 的规格自检（一次失败 20 个测试）。链路目前没人消费，代价与收益不匹配，所以改走澄清信道。**你接入时只改 `to_v3.py` 里追加那条 loss 的三行。**

## 2. 四条悬空口径我定了

原本这四条互相等待：一条是你的去重键含方案作用域与 D5"换专业不删除"矛盾，两条要改契约才能推进，一条是我定性错了。按"不阻塞 D5、不制造静默数据丢失、不擅改 RC4"直接定，细节在 `docs/member1/D05-rulings.md`。

**A. 换专业后偏好按可携带性分层**

作息类 5 键（早八 / 周五 / 下午空 / 均衡 / 每周上限）与培养方案没有因果关系 → 跨方案通用，换专业后**继续生效**，不需要用户重新声明。方案绑定型偏好（"这学期别排某门课"）记录保留但**不自动生效**，需在新方案下再确认一次。

去重键写成 `(student_id, dedup_curriculum_component(key, curriculum_id), content)`，函数在 `ai/memory_keys.py`。两个细节：

- 可携带键返回常量 `"*"`，**不用 `NULL`**——`NULL` 在唯一索引里互不相等，起不到去重作用；
- 方案绑定键**没有方案键时返回 `None` 而不是 `"*"`**，否则会把一门课的要求错误放大成全局偏好，这里应转澄清。

我**没有**给 `MemoryProposal` 加字段：RC4 已冻结，加字段可能让你 `extra=forbid` 的解析器直接失败。可携带性是"键的属性"，放键表比放传输结构稳。

**B. `pending_memory` 是 v3 的 additive 可选键，不必等 RC5**

```json
"pending_memory": { "memory_id": "...", "key": "avoid_early_class", "value": "true", "source": "user" }
```

缺省 `null`。纯增量、不改既有语义，所以不卡在 RC5。AI 侧没有它时一律澄清，这是**故意的**：确认失败比猜错 ID 删错记忆代价低得多。

**C. `source=mock` 不能 confirmed，是设计正确**

我上一轮把它记成"契约侧问题"是定性错了，那句作废。Mock 是联调造的数据，本来就不该获得跨会话生效权。D5 跨会话验收路径固定走 `source=user`，Mock 候选停在 `pending` 不计为失败。

**D. `FACT_CHANNEL_PENDING` 是阶段性降级**

理由见第 1 节末尾。不动 `IntentOperation`，接入时只改一行映射。

## 3. 需要你动手的三件事

1. `ChatContext` 加 `pending_memory` 可选键（形状见 B）。不加也能跑，只是"确认那条早八偏好"这类句子永远只能澄清。
2. 去重键的方案分量按 `dedup_curriculum_component()` 的规则取（见 A），注意 `"*"` 与 `None` 的区别。
3. 接事实通道时，把 `to_v3.py` 里那三行换成真实的 entities 投影。

## 4. 需要你追认（或给我反例）的一条

"以后每次期末周都别排早八"目前规范化成 `avoid_early_class=true`，`"期末周"` 只保留在 `source_text` 里，**不进去重键**。

我的裁定：窗口暂不进去重键，但**确认界面必须展示原话**——只显示"避开早八"就是过度概括，这条我按 bug 对待。如果你要求把窗口纳入键（`avoid_early_class=true@exam_week`），请单独提：那会改变 `content` 格式并让现有 e2e 证据失效，是一次成本明确的变更。

## 5. 验证证据

| 项 | 位置 / 值 |
| --- | --- |
| 交付记录 | `docs/member1/D05.md`（第七节是裁定） |
| 裁决单 | `docs/member1/D05-rulings.md` |
| 兼容性 | `docs/member1/compat-d0a0d4f-d05.md`：**COMPATIBLE**，6 项全 PASS（56 无损 + 4 声明降级） |
| 跨会话链路 | `artifacts/member1-d05/e2e-cross-session.md`：**6/6**，三种说法跨三个 session 收敛到同一 `memory_id`（`9a75d612…`），`content` 恒为 `avoid_early_class=true` |
| 测试 | 全量 **410 passed** |
