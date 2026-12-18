# FINAL-08C 问答完整性、官方证据一致性与模型调用效率最终优化报告

基于 FINAL-08B HEAD `e2bf323`，保留 07A/B/C/D、08A/B 全部成果。只改问答链路，未动推荐算法、课程数据、Planner、CreditAudit、MemoryGuard、前端；`main`/D10/RC4 未动，`publish_server.py` 保持未跟踪。

## 一、修复的真实问题

| 缺陷 | 根因 | 最小修改 |
|---|---|---|
| 单门课程查询触发 `search_rules`+`course_details`、4 次调用/18704 Token | `asked_domains` 把"属于哪一类/培养方案第几页"误判为规则域；课程代码正则 `\b` 在中文旁失效 | `official_evidence.py` 单课事实查询去 RULE 灯；`native_runtime.py` 三处改 ASCII 边界、扩展确定性快速路由 |
| 正文 `[1]` 但 sources 只有 `[2][3]` | `verified_rule_answer` 的单括号引用在 `used_refs` 冻结后生成，未登记 | 插入 direct 时按尾号回登 scoped reference |
| 内部字段 `gaps/unknown_codes/receipt/deliverable` 泄漏 | `strip_internal_meta` 只过滤带下划线+元词的句子 | 扩展为协议字段名白名单整句过滤 |
| 先修未知提示重复多次 | 三个生产者各追加一次 | 固定模板句去重（保留 course-specific 实质回答）；源头拦截重复追加 |
| 括号未闭合、断句残片 | 事实核验删句后未做结构修复 | `balance_fullwidth_parens`；移除有实质结果时的笼统占位句 |

新增 `answer_coverage.citation_subset_ok/cited_ids`：正文/卡片引用集合须为实际来源 ID 子集。

## 二、离线回归

- 新增 `tests/test_p0_final08c_answer_integrity.py` 32 例。
- FINAL-07/08 系列 + 本轮：**276 passed**。
- 全量：**1263 passed / 3 failed**；3 项为历史冻结基线失败（`test_phase2_workflow` 14vs15、`test_d01_review` schema 快照、`test_academic_capabilities` fixture 过时），非本轮引入，未改测试标准。

## 三、真实 qwen-plus 验收

全新隔离 `/tmp/pp_final08c.sqlite`，2024 信息管理 / 2025 数字贸易实验班两套方案，8 轮串行，`trace.build=e2bf323…-dirty`（工作树含本轮未提交修改）。

| 轮 | 主题 | 调用/Token | 关键结果 |
|---|---|---|---|
| R1 | 开放咨询 | 4/3756 | 直接给思路，未列课程 |
| R2 | 单门课程代码事实 | **2/6807** | `search_courses:ok`，无 `search_rules`；引用 [1] 有来源 |
| R3 | 多课程组合 | 5/20966 | 三门课代码/学分/类别，三来源 |
| R4 | 课程事实+个人建议 | 3/7863 | 事实与引用正确；建议生成偏简（见剩余风险） |
| R5 | 规则组合 | 3/10911 | `search_rules:ok`，[1][2][3] 全部有来源 |
| R6 | 政策原文缺失 | 3/8207 | 如实标注资料缺口 |
| R7 | 清单外课程追问 | 5/17762 | 事实保留，先修提示去重 |
| R8 | 课程→职业方向切换 | 3/4654 | 正确转为 consultation，0 无关工具 |

合计 **80926 Token / 28 调用**；全部 HTTP 200，无 502/504、无 failure、无悬空引用、无内部字段泄漏。

**对比基线**：单门课程查询 18704 Token/4 次调用 → **6807 Token/2 次调用**（Token −64%，调用 −50%）。

## 四、剩余风险

- R4 的"一般选课顺序建议"输出偏简/偶有缺失：已验证 `NativeFacts.ground` 对一般建议句 `supports=True`、不会被删，属模型生成层在 temperature=0 下的波动；事实核验、引用完整性均正确。未强行注入固定模板建议，避免机械模板与虚构个人经历。
- R3/R5 部分答复仍带"目录核验结果/规则原文摘录"重复段，属 `answer_coverage` 结构化补齐，与正文同源、无新事实错误。
- 全量 3 项历史 pytest 失败未处理（冻结基线，非本轮）。

## 五、修改文件与提交

- `backend/app/official_evidence.py`、`backend/app/native_runtime.py`、`backend/app/answer_coverage.py`
- `tests/test_p0_final08c_answer_integrity.py`、`tests/acceptance/final08c/*`、本报告
- 未推送、未合并 main；分享地址不变。
