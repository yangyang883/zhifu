# D7 · 硬性学分上下限的结构化解析（AI 侧）

对应组员3 本轮点名的 7 项。基线 `origin/integration/system-v1`（`0b9321f`），
分支 `feature/member1-d07-credit-bounds`。

起点是组员4 在 `integration-system-v1-verification.md` 里登记的明确缺口：

> **`ai/intent_schema.py`（归组员 1）**：`ConstraintKey` 无 `credit_bounds`，
> `GoalUpdate` 仅有 `target_credits`，无 `min_credits` / `max_credits` 字段

这条判断是对的，但**修法不是给 `GoalUpdate` 加两个字段**——见第二节。

## 一、一句话结论

「尽量修 18」与「必须修 18」现在是**两个不同字段**：前者 `goal.target_credits`（软目标，
进 `SoftPreferences`），后者 `constraints.credit_bounds`（硬边界，进 `HardConstraints`）。
硬边界那一侧 AI、gateway、StateDelta 三段已贯通，真实 HTTP + 真实 Qwen 跑出
`ADD → UPDATE（合并）→ UPDATE（固定）→ REMOVE` 的完整序列。

## 二、为什么不给 `GoalUpdate` 加 min/max

组员4 的缺口描述里，"`GoalUpdate` 缺 min/max" 是**症状**，不是解法。若照字面补字段，
同一个语义会有两个落点：

| 落点 | 消费方 | 语义 |
| --- | --- | --- |
| `goal.target_credits` | `SoftPreferences.target_credits` | 尽量、偏好、评分排序 |
| `goal.min_credits` / `goal.max_credits`（假如新增） | 无（`HardConstraints` 只从 `constraints.credit_bounds` 取值） | 硬淘汰 |

规划模块的 `HardConstraints(min_credits, max_credits, credit_bounds_is_hard)` 已经存在，
`orchestrator.WRITABLE` 里也早就写了 `"constraints.credit_bounds"`。也就是说**后端与规划
两侧的落点都是现成的**，缺的只是 AI 产不出这个键。所以本轮的改法是把 AI 侧接到既有落点上，
`GoalUpdate` 一个字段都不加。

## 三、字段映射（组员3 要的"统一现有字段映射"）

| 用户说法 | AI 内部 | v3 投影 | StateDelta | 规划消费 |
| --- | --- | --- | --- | --- |
| 尽量 / 最好 / 目标 修 18 | `goal.target_credits=18` | `PLAN_UPDATE` + `entities.goal` | `ADD/UPDATE goal.target_credits = 18` | `SoftPreferences.target_credits` |
| 必须 / 至少 修 18 | `constraints[{key:"credit_bounds", action:"add", params:{min_credits:18, hard:true}}]` | `PREFERENCE_UPDATE` + `constraints[].key="credit_bounds"` | `ADD constraints.credit_bounds = {min_credits:18, hard:true}` | `HardConstraints.min_credits` |
| 最多 22 | 同上，`params:{max_credits:22, hard:true, partial:true}` | 同上 | `ADD/UPDATE …, value={max_credits:22, hard:true}` | `HardConstraints.max_credits` |
| 固定 / 正好 18 | `params:{min_credits:18, max_credits:18, hard:true}` | 同上 | `…={min_credits:18, max_credits:18, hard:true}` | 两值相等即精确学分 |
| 取消 / 不要学分限制 | `action:"remove"`, `params:{}` | 同上（action=remove） | `REMOVE constraints.credit_bounds` | 约束消失 |
| 下限大于上限 | `CLARIFY` / `invalid_credit_bounds` | `CLARIFY` + `clarification_info` | 无 | 无 |

**`params` 只认四个键**：`min_credits`、`max_credits`、`hard`、`partial`。
`hard` 恒为 `true`（进了这个键就是硬约束）；`partial:true` 表示"只说了单边"，
由 gateway 合并到现有值上——不合并就会把没说的一边静默抹掉。

映射是**单向对齐既有契约**：`IntentConstraint.key` 是 `Identifier`、`params` 是
`JsonValue`，`constraints.credit_bounds` 已经在 `WRITABLE` 白名单里，所以
`backend/app/contracts/v3.py` 与 `db/` 层**零改动**（`git diff` 与 `d0a0d4f` 逐字一致）。

## 四、AI 侧改动

### 1. `ai/intent_schema.py`

- `ConstraintKey.CREDIT_BOUNDS = "credit_bounds"`：键名与 `WRITABLE`、`HardConstraints`
  完全一致，不自造别名——同名才不会被 `ScopeError` 拒绝。
- `ClarifyReason.INVALID_CREDIT_BOUNDS`：非法区间单独一个原因。塞进
  `conflicting_constraint` 会把"口径不清"和"你想保留哪条"混成一句问话。
- `normalize_model_payload()` 增 `goal.horizon` 方言归一：真实模型写
  `"current_semester"`，而 `horizon` 是封闭三值（`next_term` / `this_year` /
  `until_graduation`），不归一就 `E-SCHEMA-INVALID`。规划总是提前排，所以
  "这学期" → `next_term`。

### 2. `ai/resolution.py`

新增 `normalize_credit_bounds()`，四件事：

1. **别名归一**：`min` / `lower_bound` / `minimum_credits` / `"18 学分"` 一律并到
   `min_credits`；`fixed_credits` / `exact_credits` 展开成 `min == max`（固定学分，
   不新增字段）。整数写成整数，避免 `18.0` 与 `18` 在证据里两副面孔。
2. **局部修改标记**：只给单边 → `partial:true`，**不**替用户补另一边。
3. **非法区间澄清**：下限大于上限、负数、单边超过 40（毕业总学分通常 160）→
   `invalid_credit_bounds`。**不自动调序**——把 20/10 悄悄改成 10/20 是替用户做决定。
4. **操作名对齐**：只有 `credit_bounds` 一条时，按 `action` 回正
   `ADD_CONSTRAINT` ⇄ `REMOVE_CONSTRAINT`。真实模型把"取消学分限制"写成
   `ADD_CONSTRAINT + action=remove` 的概率很高。

另外两处必须修、不修就会错的：

- `revise_constraints` 的"取消/修订"分支要**排除 credit_bounds**。
  `has_correction_marker("改成")` 命中「上限改成 22」时，原逻辑会把它改写成 `remove`，
  新值连 `params` 一起丢掉——用户只说"改上限"，结果得到"取消限制"。
- `has_rollback_marker` 含"撤销"，而「撤销学分限制」不是回滚方案。加了
  `bounds_removal` 标志把它挡回去，否则用户会被问"要撤回到哪一版方案"。
- `requires_confirmation` 回正：`credit_bounds` 且作用域是 `current_plan` 时强制
  `false`。模型把「必须」读成"需要确认"时，v3 契约会以
  `Unconfirmed intent cannot supply executable state deltas` 拒绝整轮。

### 3. `ai/prompts/pathpilot_v1_2.py`（v1.2.6 → v1.2.7）

新增「学分约束规则（D7）」：软/硬分流表、`params` 四键、局部修改只写一边、
非法区间必须澄清、`horizon` 三值、"撤销学分限制不是回滚"。指纹
`1123ea1bd853`。

### 4. 集成接线两处（**请组员3 review**）

这两处不改就永久跑不通，所以一并修了，但都在集成层、不碰 `contracts/v3.py` 与 `db/`：

| 文件 | 问题 | 修法 |
| --- | --- | --- |
| `ai/intent_parser.py` | `parse()` 把 `execution` 吞在内部，HTTP 侧拿不到。`project_to_v3` 对 `source="qwen"` 强制要求 provenance，qwen 模式必 500（mock 因 `source=mock` 不受限，所以测试一直绿） | 新增 `last_execution` 出口，调用前清空避免失败轮残留 |
| `backend/app/intent_gateway.py` | ① 投影没传 `execution` / `prompt_version`；② `NATIVE_KEYS` 无 credit_bounds，模型看不到当前上下限；③ `constraints` 分支 `continue` 掉 credit_bounds，永远不产 delta；④ `requires_confirmation` 时不拦 delta | 四处小改：传 provenance；`NATIVE_KEYS` 加键并解包 `params={"value": dict}`；credit_bounds 按 partial 合并 + 存在性定 ADD/UPDATE；待确认不产 delta |

## 五、真实证据

### 1. 真实 Qwen 七轮（`--script credit`）

`python scripts/member1/real_qwen_probe.py --script credit` → `artifacts/member1-d07-credit-bounds/`

| # | 输入 | 结果 |
| --- | --- | --- |
| 1 | 这学期尽量修 18 学分 | `UPDATE_GOAL` / `target_credits=18`，**无** credit_bounds |
| 2 | 不对，这学期必须修满 18 学分 | `credit_bounds[add] min_credits=18, hard=true` |
| 3 | 最多别超过 22 学分 | `max_credits=22, partial=true` |
| 4 | 就把学分固定在 18 学分吧 | `min_credits=18, max_credits=18` |
| 5 | 这学期学分控制在 18 到 20 之间 | `min_credits=18, max_credits=20` |
| 6 | 取消学分限制 | `credit_bounds[remove]`，`params` 空 |
| 7 | 这学期最少 20 最多 10 学分 | `CLARIFY / invalid_credit_bounds` |

7/7 无错误，均 5.2 s。`turns.jsonl` 每轮含脱敏 messages、模型原话、`goal`、`constraints`、
耗时、Prompt 版本与指纹。

### 2. 真实 HTTP 六轮（第 7 项）

`python scripts/member1/http_qwen_rounds.py` —— 起真 uvicorn、走 TCP、`PATHPILOT_AI_MODE=qwen`：

| # | 输入 | HTTP | intent | state_delta |
| --- | --- | --- | --- | --- |
| 1 | 这学期尽量修 18 学分 | 200 | `PLAN_UPDATE` | `ADD goal.target_credits=18`、`ADD goal.horizon=next_term` |
| 2 | 这学期至少得修 18 学分 | 200 | `PREFERENCE_UPDATE` | `ADD constraints.credit_bounds = {hard, min_credits:18}` |
| 3 | 最多别超过 22 学分 | 200 | `PREFERENCE_UPDATE` | `UPDATE … = {hard, min_credits:18, max_credits:22}` ← **局部合并生效** |
| 4 | 就把学分固定在 18 学分吧 | 200 | `PREFERENCE_UPDATE` | `UPDATE … = {hard, min_credits:18, max_credits:18}` |
| 5 | 取消学分限制 | 200 | `PREFERENCE_UPDATE` | `REMOVE constraints.credit_bounds` |
| 6 | 这学期最少 20 最多 10 学分 | 200 | `CLARIFY` | 无（澄清不产生变更） |

第 3 轮的 `min_credits:18` 是**上一轮留下的值**，不是模型补的——这正是 `partial` 合并要证明的事。
证据：`http-qwen-rounds.json`、`http-server.log`。

### 3. 测试

`501 passed`（新增 25 项 `tests/test_credit_bounds_intents.py`），
`tests/planning/` 与 `tests/test_contracts_rc4.py` 全绿，与 `0b9321f` 基线一致。

## 六、仍需组员3 处理

1. **`planning_workflow.py` 读 `constraints.credit_bounds`**：组员4 登记的第 3 处断链。
   `HardConstraints` 参数齐了，但 workflow 还没从 state 取值构造它，所以上面的
   `state_delta` 落了库、还没进求解器。
2. `business_http.py` 的 `synthetic_catalog`（组员4 已记）会让真实目录不参与求解。
3. `pending_memory` 与记忆确认链路本轮未改动，沿用 D6 口径。

## 七、复现

```bash
# 不联网的两步
python scripts/member1/real_qwen_probe.py --check
python scripts/member1/real_qwen_probe.py --script credit --dry-run

# 真实调用（需要 .env 里的 QWEN_*）
python scripts/member1/real_qwen_probe.py --script credit   # 7 轮解析
python scripts/member1/http_qwen_rounds.py                  # 6 轮真实 HTTP
```
