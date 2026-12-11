# PathPilot RC 验收

验收日期为 2026-12-10（Asia/Shanghai）。统一集成起点为 `d6cb462afed17992473a05fc13dad2bd1034a4e4`。组员 1 交付头为 `1c0f6ba3c962538116723296d556a2e0576e2472`，功能提交为 `31826fe147c0929efa7fc5974cd1a4327653fa8e`，共同祖先为 `b05bdcf2a2a704f48d4714a26f46ea01f19ad39d`。正式合并保留两个提交的谱系。唯一冲突是双方追加的 `tests/test_academic_agent.py`，两边用例均保留。成员方的 614 和 624 项统计仅作为历史记录。

## 成员交付及契约

| 成员 | 核查结论 |
| --- | --- |
| 1 | D08 的条件化编号、三层语义、显式区间及回归已合并；本轮补 Native 接线、确定性事实对应与显式软区间。 |
| 2 | 最新在待合入列表中的 `77c8005b8a2c4ed5b75b154339431da5844fb681` 属既有 D01 契约确认，保留冻结 RC4。 |
| 4 | `47f4d6c435eb7dab823e5d22fcefc3d7b13ce4a0` 选择性纳入独立复核报告和四份脱敏证据；保留统一分支的正式统计口径。报告里的 DeepSeek 是早期基线公开复验，正式 Qwen 盲评分数留空。 |
| 5 | 工作台 `b05bdcf2a2a704f48d4714a26f46ea01f19ad39d` 在统一基线祖先链上。旧前端差异为历史验收材料；保留当前真实工作台。 |

公共契约文件无增量。已发布的 `contracts-v3.0-rc4` 解引用为 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。此次只更新统一集成分支及其开发分支。

## 可信性与业务边界

- Native 以本轮成功且完整培养方案键匹配的工具回执收集来源。课程目录只支持经过核验的目录字段。候选和模拟为工具报告。用户原话和历史可用来理解指代与查询，不能证明学分、先修、开课或学生完成状态。
- 现有协议仍拒绝不存在、跨轮或跨范围的编号。新增事实层核对明确课程代码与名称、课程学分、类别、已收录先修方向、正式毕业学分、存在来源的修读状态和规划合计。支持先修断言的引用必须包含真实关系证据。规划候选、模拟和核算不借课程 PDF 编号证明。无编号时可以直接说明缺少来源。检查覆盖明确可对应的表达和结构化字段，一般学科知识、复杂自然语言转述、新语言措辞及缺失的官方字段仍有限制。
- 已核验、用户自报、模拟和未知分别处理；未从汇总学分推断学生完成某门课。开发库继续拒绝录入正式成绩。推荐、路径和审核仅在既有授权和已核验记录范围消费数据。未核实的教学班时间继续为 UNKNOWN。
- 学期限定偏好归当前规划。长期表达或显式记忆请求才允许长期提案，读取已确认偏好无须再次授权。清晰硬区间沿用求解规则，带软措辞的区间以中点作为软目标。取消一个边界保留另一边界。个人修读建议和正式教务选课分别展示。
- PB-06 的待确认动作和授权保持服务端结构化投影。独立验证旧基线的 DeepSeek 证据、当前 RC 的浏览器模型替身、当前真实 Qwen 的阻断分别归档。后台模拟隔离和事务回归继续运行。

## 验收矩阵

| 能力 | RC 状态 | 当前证据 |
| --- | --- | --- |
| 开放式学业咨询 | BLOCKED | Native 零工具回归通过；真实 Qwen 首次调用被账户拒绝。 |
| 官方课程及培养方案查询 | PARTIAL | 当前范围目录、学分、先修与错误编号对应回归通过，专项政策与未收录资料缺口保留。 |
| 个性化课程推荐 | PARTIAL | 相同合成核验学生记录更改目标，候选和理由变化；实际浏览器以测试替身驱动真实检索。 |
| 长期学业及职业发展路径 | PARTIAL | 目标变化、继续沿用多轮会话、阶段及先修限制本地验证。未求解跨学期整体硬约束，也没有可核验开课表。 |
| 学分审核与毕业要求检查 | PARTIAL | 实际 CreditAudit、来源和已知规则运行。现有可核验记录、分类映射和实践学分限制完整毕业资格判断。 |
| 学期课程修读规划 | PARTIAL | Planner 金标及软硬区间、局部撤销通过。真实模型结果待验。 |
| 学业风险分析与情景模拟 | PARTIAL | 风险面板与实际审核已显示；Planner 的独立模拟和来源隔离回归通过。 |
| 多轮对话及可信长期记忆 | PARTIAL | PB-06 回归涵盖待确认、消费、删除与重规划；当前浏览器复验恢复和确认，真实 Qwen 生命周期待验。 |
| RC4、PB-06 浏览器交互、异常显示 | PASS | 契约零变更，两项专用后端用例及授权刷新恢复通过。 |
| 真实模型恢复 | BLOCKED | 最小 `qwen-plus` 请求 HTTP 400 `Arrearage`。 |
| 正式独立盲评及科学对照 | TODO | 封存题集由独立成员执行，账户恢复后完成真实 Qwen 模型臂。 |

## 运行证据

- Qwen 使用 DashScope OpenAI 兼容端点和 `qwen-plus`，环境变量覆盖 `.env`。可比对的端点路径和模型与成员 1 的成功留档相同。成员 1 独立账户配置在本机不可用，无法复核其当时的账户状态。真实 Vue → FastAPI/Uvicorn → 文件型 SQLite → Native → Qwen 的五个探针返回应用 503，并保留正式状态。零次、单次、多次成功工具选择的真实模型验收仍阻塞。[最小请求](../../artifacts/system-v1/release-candidate/qwen-probe.json) · [浏览器请求](../../artifacts/system-v1/release-candidate/qwen-browser.json) · [真实调用日志](../../artifacts/system-v1/release-candidate/qwen-native.log) · [状态摘要](../../artifacts/system-v1/release-candidate/qwen-state.json) · [截图](../../artifacts/system-v1/release-candidate/qwen-outage.png)
- 本地浏览器使用替身给出模型决策，底层工具正常运行。验证推荐、规划目标变化后的阶段建议、风险与证据、规划面板不被普通咨询触发。[工具日志](../../artifacts/system-v1/release-candidate/fixture-native.log) · [响应](../../artifacts/system-v1/release-candidate/fixture-browser.json) · [阶段截图](../../artifacts/system-v1/release-candidate/fixture-pathway.png) · [风险截图](../../artifacts/system-v1/release-candidate/fixture-risk.png)
- PB-06 在浏览器模拟响应中断，刷新后恢复同一待确认动作，用户通过界面授权。浏览器断言刷新前后均为同一「专业课程」类别偏好，落库一条 confirmed 记录。生命周期评分、跨会话恢复及删除另有本地回归和成员 4 历史证据。[浏览器回执](../../artifacts/system-v1/release-candidate/pb06-browser.json) · [授权截图](../../artifacts/system-v1/release-candidate/pb06-confirmed.png) · [组员 4 独立复核](../member4/final-independent-verification.md)
- 全量 Python 627/627 通过。Planner 独立评测 14/14。Vue 构建通过，Vitest 9/9。[pytest](../../artifacts/system-v1/release-candidate/pytest.txt) · [Planner](../../artifacts/system-v1/release-candidate/planner.txt) · [构建](../../artifacts/system-v1/release-candidate/vue-build.txt) · [Vitest](../../artifacts/system-v1/release-candidate/vitest.txt)
- Edge 10 项常规测试通过。原来跳过的两个用例分别依赖 `PATHPILOT_E2E_BACKEND=mock`、`qwen-unconfigured`，都要求临时开发 Token 和文件型 SQLite/Uvicorn。本轮分别启动对应后端，两项均执行并通过。合计 12 项通过，0 跳过。[常规](../../artifacts/system-v1/release-candidate/e2e-workbench.txt) · [后端显式 Mock 拒绝](../../artifacts/system-v1/release-candidate/e2e-mock.txt) · [Qwen 缺配置不回退](../../artifacts/system-v1/release-candidate/e2e-qwen-unconfigured.txt)

组员 1 的历史实测与对照基线见 [D08 原始交付](../member1/D08-evidence-native.md)。
