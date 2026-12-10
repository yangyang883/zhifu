# D10 最终开发收口：清单八项交付说明

分支：`feature/member1-d10-final-capabilities`（基于集成基线 `48693d8`，含 D09 `0c65e95` 的 cherry-pick）
完整 SHA：`16f672d81eea8d3be67673206390d1156f0ad509`
验证环境：`XueYeGuiHua - 02/.venvs/rc3`，`726 passed`

## 一、清单逐项落点

| 清单项 | 落地位置 | 判据 |
| --- | --- | --- |
| 1 协助解决真实 Qwen 调用阻断 | `qwen_env_doctor.py`（D09 带入）、`ProviderConfig.descriptor()`、非 2xx 日志带指纹；`pymupdf` 缺失降级 | `tests/test_d10_provider_diagnosis.py`（3）、`--live` 实测 200 |
| 2 目标/兴趣/基础/困难语义理解 | `ai/profile.py` + `AcademicAgent`/`NativeAcademicAgent` 注入 `user_profile` | `tests/ai/test_profile_semantics.py`（12）、`test_d10_native_profile_flow.py`（2） |
| 3 个性化推荐与理由 | `academic_advice.recommendations` 目标/兴趣措辞、弱项提示、排序 | `test_d10_advice_structure.py`（5） |
| 4 跨学期路径结构化综合回答 | `PathStage.semester`、`pathway.structured`、面板「阶段（学期）+ 学分合计」 | 同上、真实探针 `cross_semester_path` |
| 5 改变长期目标后的多轮调整 | `ProfileSignals.goal_changed` + `goal_change_note` + 提示词「按新目标重排、旧阶段只作历史」 | `test_profile_semantics`、真实探针 `goal_change` |
| 6 风险分析自然语言解释 | `risk.narrative`（依据/影响/下一步）+ 面板「风险总览」「逐条影响」「建议下一步」 | `test_d10_advice_structure.py`、真实探针 `risk_explanation` |
| 7 区分官方事实/一般知识/建议 | `EVIDENCE_LABELS`「判定口径」行 + 提示词三类分写 + 自述证据等级 | 面板测试、真实探针 `evidence_footer` |
| 8 真实模型与未见问题验证 | `scripts/member1/d10_capability_probe.py`（6 场景） | `artifacts/member1-agent-model/d10-capability-probe.jsonl` 6/6 PASS |

## 二、本轮真正修掉的三个缺陷（不是新增功能）

1. **写成正文的工具请求被当成回答**（真实触发，导致推荐场景第一次失败）
   真实 qwen-plus 会输出 `recommend_courses({"goal":"就业",...})`，甚至
   `recommend_courses(goal="就业", queries=[...])`。此前协议层把它当普通正文，
   用户会看到一串函数调用。现在 `ai/agent_protocol._recover_textual` 只在
   「整体就是一次调用 + 工具已注册 + 参数过同一套 schema」时回收为结构化调用，
   其余一律按协议错误处理；回收的 `call_id` 由服务端生成，不增加任何证据权限。

2. **`[[3]]` 简写导致整轮 502**（真实触发，路径场景失败）
   模型常省略证据 ID 的 `request_id:` 前缀。`_normalize_markers` 把数字绑回
   **本轮真实签发**的 ID，后缀唯一才映射；有歧义或没有对应仍然报错。
   这不是放宽白名单：可引用集合没有变大。

3. **回答超时被截成"部分结果"**（真实触发，所有场景都出现）
   `native_runtime` 给单次调用 16s，1400 token 的中文综合回答实测要 18–26s，
   于是"工具都跑完了却没有正文"。改为 `min(32, remaining)`，仍受 TURN_SECONDS 约束。

另外：`search_rules` 在缺少 `pymupdf` 时不再 500，而是如实说明"同届通识文件本轮未检索"。

## 三、真实模型记录（本机 qwen-plus，endpoint `dashscope.aliyuncs.com`，key 指纹 `57af1abce408`）

`python scripts/member1/d10_capability_probe.py` → **6/6 PASS**，逐条：

- `profile_semantics`：`user_profile.evidence=USER_DECLARED`，目标读成"就业"，
  弱项"数学"与时间限制进入上下文，正文用到了该目标。
- `recommendation_reasons`：出现「相关课程」「判定口径」「官方事实」，理由引用目标。
- `cross_semester_path`：出现阶段/学期结构与学分合计，并保留"未求解跨学期硬约束"。
- `risk_explanation`：出现「逐条影响」「建议下一步（非官方要求）」与
  「不能判断完整毕业资格」。
- `goal_change`：第一轮 `goal=保研`，第二轮 `goal=就业`、`goal_changed_from=保研`，
  与确定性判定一致，`state_delta` 为空。
- `model_failure`：不存在的模型名 → 404 明确失败，错误详情带配置指纹，不含密钥。

## 四、两处需要组员3 决定的边界

1. **`native_runtime` 被改了三行**（个人信号注入、`bound_curriculum` 字段、回答超时 16→32s）。
   前两项只加数据、不改接地三层；第三项是时序参数。如与你的接线冲突，可整段丢弃而
   保留 `ai/profile.py` 与 `academic_advice` 的确定性部分——能力仍可通过 JSON 协议验证。
2. **`pymupdf` 在本机 rc3 venv 缺失**（`requirements.txt` 已声明）。本轮真实探针因此走的是
   降级路径：培养方案规则摘录可用，同届通识 PDF 未检索，正文如实标注。
   集成环境此前 PDF 检索正常，说明差异在依赖安装而非代码。

## 五、给组员3 的账户对齐步骤（决策 7）

```bash
# 双方各跑一次，只输出指纹，不含 Key
python scripts/member1/qwen_env_doctor.py --live --json > env-<name>.json
python scripts/member1/qwen_env_doctor.py --peer env-<name>.json
```

判读：指纹相同而一边 Arrearage → 额度/业务空间问题；指纹不同 → 各自本地 `.env`
填同一账户的 Key，**不要发群、不要进 Git**。本机现为 `status=200 class=OK`。

## 六、提交

- 功能与测试：`16f672d81eea8d3be67673206390d1156f0ad509`
- 文档补记：`<文档提交 SHA>`
- 基线：`48693d8`（集成 `integration/system-v1`），本分支已包含 D09 `0c65e95`
- 建议合并：直接合入本分支；若已单独合过 D09，则只取本分支在 `0c65e95` 之后的提交
- 回归：`726 passed`（集成基线 588 → 含 D09 692 → 含 D10 726）
- 未改动：`ai/grounding.py`、证据协议（除回收/归一化外）、RC4 契约结构、前端
