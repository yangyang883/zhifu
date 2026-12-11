# PathPilot D10 候选验收

日期为 2026-12-11（Asia/Shanghai）。统一集成起点为 `48693d83ad52d34c358a12e490634db6ae1cd69c`，运行源码为 `c0c00452f4db4643d50c3293d4ae18e3733b6f17`。验收证据使用同一源码树，证据提交只增加报告、日志及截图。

## 合并范围

- GitHub 远端引用确认了组员 1 `abea3aa56f346db3aeb0b5d840d827408edb4c41`、功能提交 `16f672d81eea8d3be67673206390d1156f0ad509`。功能与 HEAD 的差异仅为交付文档。以固定 SHA 取得补丁并按顺序应用，保留 D09、D10 及各自测试。D09 的 `fce56b58aeead3d77259c7f40cf722664cf070bd` 与原 `0c65e95` 的稳定 patch-id 同为 `6cec5dee0b811eb2f69be1a2e439515bfc020993`。相对统一起点，该补丁缺失，应用后为 `6eed066f14e6f8d28e8eaeff8e3eaa4bf72b8ffa`。成员原始 726 项和 6/6 为独立环境数据。[D10 交付](../member1/D10-capability-completion.md)
- 组员 5 的 `eb7ef00843ba8fa80988758c611800e7c3da0b79` 与统一分支共同祖先为 `f8c391b720477157cabf01c314800907a068fb70`。选入其 D07 验收记录，并在当前前端移植可配置代理目标及纯文本网关错误回归。历史报告的六轮为百炼 `qwen-plus`，报告署名后端基线为 `f8c391b`，但六轮记录没有逐条附启动协议和后端 SHA。同组历史独立 HTTP 存档标记 `befd8e6` 和意图解析提示词版本。RC 验收以当前 Native 日志为准。[D07 前端记录](frontend-d07-acceptance.md)
- 保留 Native 三层接地、事实与证据对应检查、完整五字段服务端绑定和 PB-06 确认隔离。个人目标与能力信号仅来自当前及近期用户表达，属自报，确认过的长期偏好由服务端 MemoryGuard 提供。推荐、路径和审核继续使用当前学生及当前方案；确认的长期记录需要服务端授权。候选 ID 只用于规划确认，其他正式动作由既有工作流重新解析真实对象。
- RC4 公共契约未变。冻结的 RC4 Tag 解引用为 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。无实际排课、教务对接或课程时间录入增量。

## 真实环境与三项回归

| 项目 | 状态 | 验收依据 |
| --- | --- | --- |
| Provider 和环境 | PASS | 成员诊断脚本以 `--live --json --peer` 运行。DashScope 兼容端点及 `qwen-plus` 一致，两把密钥指纹不同，双方最小请求 HTTP 200。当前运行读取环境覆盖的统一开发配置，来源为系统工作树的 `.env`；脚本未返回账号 ID 或业务空间 ID，无法确认二者是否相同。 |
| 正文工具恢复 | PASS | 仅整条符合结构、已注册且参数有效的工具请求进入统一执行器。业务动作必须用结构化工具协议。单元回归含普通括号、未注册工具、参数错误、正文业务动作和非法引用。 |
| 引用短号 | PASS | 只将唯一匹配的简写映射到本轮签发编号；歧义、非本轮及不存在编号仍拒绝。Native 事实核验仍判断该条来源能支持的字段。 |
| 响应截断及超时 | PASS | 真实初跑长路径命中输出上限后返回已核验部分结果。调整短正文及阶段展示；Provider 默认与 Native 单次上限为 32 秒，Native 默认总预算 70 秒，Vite 代理为 115 秒，Vue 为 120 秒，保留工具轮次、去重和事务。实际候选浏览器最大耗时 16659ms。 |
| 干净部署 | PASS | 从依赖文件安装后锁定 FastAPI 0.120.1、Pydantic 2.12.3、PyMuPDF 2.2，冻结 OpenAPI 重新通过。解析了 2024/2025 届通识通修原 PDF，获得 631/564 条片段并返回页码。模拟缺少 PyMuPDF 时只有现成摘录可查，明确降级。 |

## 八项产品能力

| 能力 | 状态 | 真实浏览器观察 |
| --- | --- | --- |
| 开放式学业咨询 | PASS | 普通学习问题由真实模型直接回答。单次和组合工具轨迹见其他场景。 |
| 官方课程与培养方案查询 | PARTIAL | CMP330 的代码、4 学分和第 7 页正确。同届规则全文检索已运行，组合问句的通识通修部分未在最终回答中给出。 |
| 个性化课程推荐 | PASS | 同一合成身份先给出数据库就业目标和数学弱项，随后改为算法科研。比较两轮的推荐与阶段。 |
| 长期学业与职业路径 | PASS | 以实际路径工具、阶段回执和课程出处判定。开课与跨学期整体硬约束未核验。 |
| 学分审核及毕业要求 | PARTIAL | 实际 CreditAudit 覆盖为 PARTIAL，三态依现有证据。隔离学籍无正式成绩，无法判断完整毕业资格。 |
| 学期课程修读规划 | PASS | 真实硬区间 6–8 学分得到 8 学分候选，8–10 学分软区间得到 9 学分候选。缺失教学班和先修信息仍为 UNKNOWN。 |
| 学业风险与情景模拟 | PASS | 真实模拟与风险工具组合运行，候选、风险、毕业覆盖及 UNKNOWN 分列，模拟不写正式规划。 |
| 多轮与可信长期记忆 | PASS | 提案、刷新后授权及跨会话消费已通过。自然语言删除请求先澄清，界面指定对象后删除并重规划。数据库一条已删除记忆，正式规划为零。 |

计划只表示个人修读建议。实际教学班、开课及未核验硬约束保持 UNKNOWN。课程与培养方案证据受限于当前已纳入的数据，不据此补造修读记录、专项政策或完整毕业资格。正式独立盲评、对照与 MemoryGuard 消融为 TODO，由独立成员使用封存题集执行。

## 可复核证据

最终真实 Vue 浏览器发起 15 轮合成请求，均返回 HTTP 200，其中 1 轮明确澄清。使用真实 Uvicorn、Native、文件型 SQLite 及 DashScope。

- [真实浏览器 HTTP 和内容](../../artifacts/system-v1/d10-release/browser.json) · [Native 与真实模型调用](../../artifacts/system-v1/d10-release/native.log) · [最终数据库摘要](../../artifacts/system-v1/d10-release/state.json) · [修复前浏览器报告](../../artifacts/system-v1/d10-release/before-browser.json) · [路径截图](../../artifacts/system-v1/d10-release/path.png) · [模拟截图](../../artifacts/system-v1/d10-release/risk.png)
- [最小 Qwen 请求和环境比对](../../artifacts/system-v1/d10-release/qwen-diagnostic.json) · [PDF 及摘录降级](../../artifacts/system-v1/d10-release/deployment.json)
- Python 727/727，Planner 14/14，Vue 类型检查及生产构建成功，Vitest 9/9，Edge 12 通过、0 跳过（常规 10、专用后端 2）。[Python](../../artifacts/system-v1/d10-release/pytest.txt) · [Planner](../../artifacts/system-v1/d10-release/planner.txt) · [Vue](../../artifacts/system-v1/d10-release/build.txt) · [Vitest](../../artifacts/system-v1/d10-release/vitest.txt) · [Edge](../../artifacts/system-v1/d10-release/e2e.txt)
