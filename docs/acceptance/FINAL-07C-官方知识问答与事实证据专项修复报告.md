# FINAL-07C 官方知识问答与事实证据专项修复报告

基于 HEAD `72778fd`（FINAL-07B），保留前两轮修改。只修官方事实与证据约束，不改官方资料、正式培养方案、Planner、MemoryGuard、推荐评分与知识库。

## 一、真实根因

核查 `agent_tools.py` / `native_facts.py` / `answer_coverage.py` / `native_runtime.py` 的检索→回执→证据选择→回答链路后，定位 S2-T4、S3-T2 的共性根因：

1. **证据门禁是全局二元的，不按事实类型绑定回执**。`NativeFacts.supports()` 只做「有回执时的一致性矛盾检测」，对无对应类型回执的确定性校内断言几乎不拦；`ai/grounding.py` 的 `_LIMITATION` 又把含「查不到」的整句豁免，于是「官方目录里查不到它的先修课；既没有强制前置课，也没有建议前置课」「即无硬性前置要求」被当成诚实未知放行。
2. **一个 `search_courses` 回执即可放行规则与政策问题**。S3-T2 被判 `deliverable=catalog`、首查 `search_courses`，`official_tools` 门禁因「任一官方回执 ok」而不触发，`policy_explanation` 又只在 `search_policies` 非空时启用，导致 `sources=[]` 的无来源泛化断言（通常占总学分 1/3、毕业论文通常单独计 2–4 学分、英语需通过校内分级考试）。
3. **复合问题没有按子问题判证据，且缺证据时会整体替换回答**。`policy_question and not policies` 与 `official_tools` 两处固定否定句直接覆盖 `final`，违反「禁止因其中一项缺少资料而丢弃整个答案」。

## 二、实际修复

- 新增 `backend/app/official_evidence.py`（纯函数、无模型调用）：把官方事实分为 `course / prerequisite / rule / policy / syllabus / record` 六域；`asked_domains()` 按子句「询问意图 + 域词」识别用户真正问的官方事实；`evidenced_domains()` 严格按回执类型点亮域（课程检索不点亮规则/政策/先修/大纲，政策仅索引不点亮政策，能力标签不点亮课程，教学大纲在本产品无官方来源）；`unproved_domain()` 拦截域内无有效回执的确定性断言，保留诚实未知、一般建议、分析性关联；`unverified_notes()` 按未覆盖的子问题单独标注未知。
- `native_facts.py`：`NativeFacts` 计算 `evidenced`，`ground()` 逐句叠加域门禁；课程身份（代码/书名号）+ 课程回执时由既有 `supports()` 校验学分/类别，不因类别词被误判为规则断言。
- `native_runtime.py`：规则类官方事实的首查绑定到 `search_rules`（`EvidenceNeed.first_tool` 增加 `search_rules`，`first_read` 提供合法 `queries`）；复合轮不再用固定否定句整体替换 `final`；在最终 `notes` 里追加按子问题的未知说明，已答部分不动。

未重新下载官方资料、未改培养方案/PDF、未取消事实核验、未把 PARTIAL 提升为完整覆盖。

## 三、离线正反例回归

新增 `tests/test_p0_final07c_official_evidence.py` 共 45 例：域严格对应（含 ANALYTICAL_CAPABILITY、索引政策、失败回执、 syllabus 恒无来源）、无回执断言拦截（先修否定/规则数值/政策条件/教学内容）、诚实未知与一般建议保留、其他课程回执不可挪用、课程身份不被误判为规则、`ground()` 端到端、复合子问题未知标注、检索绑定与推荐轮不被改写。

全量回归 **1143 passed / 4 failed**，4 项与 FINAL-06 冻结基线一致（`test_p0_stability`、`test_phase2_workflow`、`test_d01_review`、`test_academic_capabilities`），非本轮引入，未改测试标准。

## 四、真实 qwen-plus 验收

全新隔离 `/tmp/pp_final07c.sqlite`，无预置记忆/记录，冻结方案 SHA256 `8f16bdb6…`，覆盖 2024 级 `uibe-2024-120102-none` 与 2025 级 `uibe-2025-080910T-数字贸易实验班`。

| 轮 | 主题 | 真实回执 / 业务证据 |
|---|---|---|
| F1 | 多课程复合 + 先修子问题 | `search_courses: ok`＋`course_details: ok`；BDT209/BDT214/BDT215 均 4 学分专业课程，来源第 32/37/47 页；先修子问题单独标注「不能解释为没有先修要求」，三门课答案未丢弃 |
| F2 | S2-T4 原句先修追问 | 无「没有强制前置课 / 即无硬性前置要求」；「无记载 ≠ 无要求」，附「本轮没有取得官方先修关系回执…不能解释为没有先修要求」 |
| F3 | S2-T2 组合规则 | `search_rules: ok`；70/14/171/145/28 与第 41/42/46 页一致；明确「专业课程未在规则中单独列出最低学分」 |
| F4 | S3-T2 原句毕业条件 | `decisionBasis=规则类官方事实先检索官方规则`，`search_rules: ok`；146 学分（第 24 页）、实践教学 28 学分（第 21 页）；无原报告三类泛化断言，`sources` 非空 |
| F5 | 学校政策追问 | `search_policies: ok`；明确「未检索到休学与复学条款的原文内容」，政策资料块给出适用范围与「现行性待核验」，未生成资格/时间/学分条件 |
| F6 | 官方事实与个人建议混合 | 首次仅剩背景句（门禁把课程行误判为规则域）；共性修复后单独复验给出「BDT106 3 学分、专业课程」＋第 40 页来源＋选课顺序建议；二次复验消除一句教学内容泛化断言 |

逐条核验结果（`pp_final07c_verify.json`）：课程代码/学分/类别与两套方案 staged 目录一致；答案中的规则数值全部落在对应方案 staged 规则集合内（**不支持数值 0**）；所有 `sources` 的 file/page 均能在 staged 规则或课程 evidence 中定位；**UNKNOWN 被当作官方否定结论 0 条**、**S3-T2 类无源泛化断言 0 条**、**首次 6 轮无证据断言 0 条**、诚实未知表述 16 句、**HTTP 非 200 = 0**、502/504 = 0。

首次结果未覆盖：F6 首次暴露的门禁误伤以及首次复验的一句「覆盖…核心主题」教学内容断言，均以共性词表修复并**单独复验**（`/tmp/pp_final07c_recheck.json`、`_recheck2.json`），最终复验无证据断言 0 条。

## 五、证据覆盖与剩余真实资料缺口

- F4 只交付了课程学分 146 与实践教学 28 两类，未列全通识 14 / 通修 67 / 专业 65，属 PARTIAL 覆盖，未人为提升为完整；F4 正文有证据复核后的断裂行。
- F5 政策库仅索引/网页摘要：`A07/A08/A09/B01/B02` 等 `sections=0`，`A01` 为历史原件现行性待核验；休学/复学条款原文缺失是**真实资料缺口**，本轮如实标注而非补写。
- 两套方案的 `coverage` 均为 `PARTIAL`；课程能力标签仍是分析性关联，官方教学大纲未纳入资料，系统不得断言课程具体教学内容。
- F2 复验中出现内部字段名 `unknown_codes` 与指代不明的「这三个代码」，属回答呈现边缘，不在本轮证据约束范围。
- 既有 4 项 pytest 失败不在本轮范围。

## 六、用量与提交

真实 qwen-plus 合计 **96801 Token / 30 次调用**（首次 6 轮 67042 / 20 调用；补充复验 29759 / 10 调用）。独立提交、未推送；`publish_server.py` 保持未跟踪，`main` / D10 冻结基线 / RC4 Tag 未动。
