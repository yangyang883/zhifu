# 集成阶段 · 给组员3 的反馈（可直接发送）

对应组员3 的 7 项集成任务与「要不要提供 API Key」的提问。
交付分支 `feature/member1-d05-ai`，HEAD `eef1192`，已推远端。

---

组员3 好，**API Key 不用你提供了**，已经放进 `.env` 跑通全流程。第 1、6、7 项已完成；
第 2、4、5 项接口在我这边备好了，落点在你侧。以下是结论。

## 已交付

分支 `feature/member1-d05-ai`，HEAD **`eef1192`**（已推远端）。

**第 1 项 · 真实调用入口与依赖配置**

- 库入口（后端集成用这个，别复制脚本逻辑）：
  `IntentParser(mode="qwen", provider=QwenProvider(ProviderConfig.from_env()))`
- 脚本入口：`scripts/member1/real_qwen_probe.py`，`--check` 自检不联网 / `--dry-run` /
  默认 8 轮 / `--errors` 异常联调
- **`requirements.txt` 补了 `httpx>=0.28,<1`**。这不只是"真实调用缺依赖"：`ai/provider.py`
  在模块顶层 `import httpx`，按旧 `requirements.txt` 部署的环境**连 mock 都 ImportError**。
  集成分支目前无这条，合并本分支自动修复。
- 凭据只走 `.env`（已 gitignore），模板 `.env.example`。`mask_secret()` 掩掉所有落盘位置，
  证据文件里只有 `sk-w…（117 位）`
- 说明文档：`docs/member1/D06-integration-entry.md`

**第 6 项 · 6–8 轮真实验证：8/8 无错误**

qwen-plus，Prompt `pathpilot-intent-v1.2.6`（指纹 `6af42ce1f362`），temperature 0，
单轮 4.6–7.3 s（均 5.5 s）。

覆盖：查询类不产生变更 / 长期偏好只提案 + 待确认 / 本轮约束不升长期 /
确认语句精确指认 / SWITCH 只给身份线索 / 学业事实候选 / 同句两条约束并存 / 无 ID 删除必须澄清。

证据：`artifacts/member1-real-qwen/{turns.jsonl, errors.jsonl, report.md}`
—— 每轮含脱敏 messages、**模型原话**、模型名、Prompt 版本与指纹、耗时、错误码。

**第 7 项 · 真实异常联调：3/3 符合预期**（真实 HTTP，不是 mock 注入）

| 场景 | 构造 | 实际 |
| --- | --- | --- |
| 超时 | `timeout=0.01` | `E-QWEN-TIMEOUT`（24.5 ms） |
| 无效 Key | `sk-invalid-000000` | `E-QWEN-HTTP` 401（290 ms） |
| 不存在模型 | `no-such-model-xyz` | `E-QWEN-HTTP` 404（273 ms） |

「输出非法」不造假注入，靠真实模型产出 + `extract_json_object` 截取 + `INVALID_JSON` 拒绝。

## 真实跑起来才暴露的六个问题（mock 永远看不见，review 时请留意）

1. **4 类操作全部 `E-UNKNOWN-OPERATION`**：prompt 的「14 类操作」清单写的是 v3 投影名
   （`PREFERENCE_UPDATE` / `PLAN_UPDATE` / `CREDIT_AUDIT` / `SCENARIO_SIMULATION`），
   内部枚举没这些名字。改列内部名，并在**模型产出边界**加 `normalize_model_payload()`
   做别名归一；`PREFERENCE_UPDATE` 按 `constraints[].action` 拆 ADD / REMOVE，
   add/remove 混在一句抛 `E-AMBIGUOUS-INPUT`，不猜。
2. **`constraints: null` 崩进程**（`TypeError`）：边界把 4 个列表字段的 `null` 归一 `[]`。
3. **`E-SCHEMA-INVALID` on `confidence`/`read_only`/`requires_confirmation`**：
   prompt 没标必填，模型给 `null`。已标必填 + 取值规则。
4. **`identity.cohort` 类型不符**：模型写 `"2025"`，schema 要整数。容忍数字字符串转整数。
5. **上下文自相矛盾**：写「培养方案：2024 级 DEMO-FIN」又写「（未确定，不得自行假定…）」，
   模型照后者追问年级专业。改 `build_messages(..., curriculum=...)`，按方案键出「已确定」。
6. **确认时条目缺 `key`**：模型写 `{id, value}`。现在上下文把 ID 与条目分开写，prompt 固定
   `memory` 形状为 `{key, value, scope, confirm_required}`，`resolution` 在 ID 指认成功后
   **按后端下发的候选补齐** `key/value`——精确指认，不是猜。

测试 **425 passed**，新增 9 项锁住上述方言与提示矛盾。compat 6 项仍全 PASS。

## 需要你配合的三处（落点在你侧，我做不了）

1. **`ChatContext` 加 `pending_memory` 可选键**（v3 additive，形状见 `D05-rulings.md` 第 B 条：
   `memory_id` / `key` / `value` / `scope` / `source`）。不加也能跑，但确认类语句只能一直澄清。
   第 4 轮现在通的唯一原因，是脚本按第 2 轮真实产出的 key/value 生成了 ID。
2. **记忆候选 ID 由你建库时 `uuid5` 生成**，随上下文下发；AI 侧不再自己造 ID。
   之前硬编码 `mem-avoid-early-001` 且 value 写「长期避开早八」就是 bug 源——
   与规范值 `true` 冲突会导致去重分裂。这是第 2 项全链路的前提。
3. **第 4、5 项**：SWITCH 回填值、真实规划请求，我这边只到「只给身份线索、目标由 Resolver
   回填」的口径，回填后的业务动作提案需要你的方案数据我才能验收。

## 两处验收时不要放口的口径

- 第 6 轮「我 DS201 挂了」现在走 `ClarifyReason.FACT_CHANNEL_PENDING`，**不是**直接产
  FAILED / USER_DECLARED 候选落库。原因：新增 `DECLARE_FACT` 会与 `PROFILE_SETUP` 共用 v3
  落点、破坏「操作唯一性」断言（实测炸 20 个测试）。这是阶段性降级，等你在 v3 给出事实通道
  落点我再接，不要临时改成"先落 fact"。
- 第 8 轮无 ID 删除必须澄清（`missing_field`）。演示时别为了顺畅临时放行，
  那等于放弃「只认上下文里的 ID」这条防伪线。

## 拉取

```bash
git fetch origin
git checkout feature/member1-d05-ai          # 或 cherry-pick eef1192 到集成分支
```

合并后先跑 `python scripts/member1/real_qwen_probe.py --check`（不联网）确认依赖齐了，
再跑 `--dry-run` 确认契约形状，最后才跑真实 8 轮。
