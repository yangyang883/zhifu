# PathPilot 学业能力收口验收

验收日期为 2026-12-10（Asia/Shanghai）。目标分支为 `integration/system-v1`。执行前远端基线为 `cb15bf31356e525ef334d6d16edaa8f6c3acbabb`。

## 集成范围

- Native 工具增加 `recommend_courses`、`academic_pathway` 和 `academic_risk`。推荐在会话绑定的五字段培养方案内检索，排除经核验且已确认的通过及在修记录，使用已确认课程类别偏好辅助排序。模型把当前目标、能力、兴趣和负担转化为检索输入，临时信息留在当前会话。推荐理由、官方先修和待核验信息分别展示。
- 长期路径包含当前阶段、目标、能力差距、阶段课程、技能、实践及风险。服务端核验课程是否属于绑定方案，已通过课程不再推荐，已核验的先修未在可信记录或较早建议阶段满足时暂缓推荐。阶段建议没有进行跨学期硬约束求解，开课、教学班时间及实际可修性待核验。
- 综合风险复用 CreditAudit，结合核验记录、正式激活状态以及本轮已执行的 Planner 或情景检查。按已有记录标示已满足、未满足或证据不足。必修只核对目录明确标注的项目，覆盖不全时给出缺口。学业进度、负担及职业匹配属于建议。未建立毕业资格总判定或风险概率。
- 课程、毕业规则和先修引用走 Native 本轮证据映射。模型生成的技能、目标及风险文字继续过接地和证据复核。Vue 使用已有会话渲染机制显示建议和来源，规划卡标为学期课程修读建议；个人规划确认与学校正式选课分别显示。RC4 响应和发布 Tag 保持原样。
- 组员 4 最新 `1a398a0735e67e2a10a0e792fca337d04b4c866a` 相对基线仅一条待合入提交。本轮选择性纳入 PB-06 历史复现档案，沿用统一分支已验证的分模型、单列缺失及 BLOCKED 统计语义。组员 4 的备选统计器改变分母并支持混模，相关说明与脚本保留在成员分支。其他未合入引用是既有 D6/D7、前端验收及契约评审分支，本轮保留统一分支既有实现。

## 真实 Qwen 诊断

当前可用配置与组员 1 成功留档均使用 DashScope OpenAI 兼容接口及 `qwen-plus`。本地无独立组员 1 账户配置，因此账户身份及当时账务状态无法比对。当前最小真实请求返回 HTTP 400 `Arrearage`，Provider 归类为 `E-QWEN-ACCOUNT-UNAVAILABLE`。浏览器五个真实请求进入 Native 与 Qwen，应用返回 503 系统错误和恢复提示。工具未执行，会话和正式状态未产生结果。完整的真实 Qwen 零次、单次、多次工具验收及独立盲评仍阻塞。

- [最小真实请求](../../artifacts/system-v1/academic-capabilities/qwen-probe.json)
- [真实浏览器 HTTP 结果](../../artifacts/system-v1/academic-capabilities/qwen-browser.json)
- [Native 与 Qwen 日志](../../artifacts/system-v1/academic-capabilities/qwen-native.log)
- [真实请求后数据库摘要](../../artifacts/system-v1/academic-capabilities/qwen-state.json)
- [浏览器账户故障截图](../../artifacts/system-v1/academic-capabilities/qwen-outage.png)

## 本地开发验收

使用 Edge、Vue、FastAPI/Uvicorn、文件型 SQLite、Native、适用范围内的官方数据和实际业务工具。模型决策与复核使用测试替身。三轮浏览器验证分别调用推荐，推荐与路径组合，以及 CreditAudit 风险工具：三轮均返回 200，无规划、无状态变更和无记忆写入。对照测试使用同一 2025 届培养方案及同一条合成核验通过课程记录（在 Repository 读取边界提供），切换数据库与算法目标，候选随目标改变且已通过课程持续排除。路径回归验证了已核验先修推迟到后续阶段、本轮证据及模型回显的未知课程代码不得通过接地。开发库的隔离约束禁止写入正式已核验修读记录，本轮保留该约束。实际浏览器使用无正式成绩的隔离库，个人成绩覆盖仍需合法的可信记录来源。

- [浏览器响应与官方来源](../../artifacts/system-v1/academic-capabilities/fixture-browser.json)
- [调用工具和证据编号](../../artifacts/system-v1/academic-capabilities/fixture-native.log)
- [浏览器跑完后的正式状态摘要](../../artifacts/system-v1/academic-capabilities/fixture-state.json)
- [推荐截图](../../artifacts/system-v1/academic-capabilities/fixture-recommendation.png) · [长期路径截图](../../artifacts/system-v1/academic-capabilities/fixture-pathway.png) · [风险及毕业条件截图](../../artifacts/system-v1/academic-capabilities/fixture-risk.png)

## 八项能力状态

| 能力 | 状态 | 已有证据及剩余范围 |
| --- | --- | --- |
| 开放式学业咨询 | BLOCKED | 真实浏览器走 Native，当前账户拒绝真实模型调用。 |
| 官方课程及培养方案查询 | PARTIAL | 当前方案课程与 PDF 页码已通过本地实际工具检索；专项政策、未收录课程细节和部分先修未知。 |
| 个性化课程推荐 | PARTIAL | 同一核验记录的不同目标对照、候选排除和浏览器展示通过；真实 Qwen 自主检索待验。 |
| 长期学业及职业发展路径 | PARTIAL | 阶段建议、目标切换、已知先修、页码和限制本地通过；真实模型路径生成待验。 |
| 学分审核与毕业要求检查 | PARTIAL | 已激活绑定方案执行实际 CreditAudit；分类、实践、记录完整度与先修覆盖仍限制完整毕业资格判断。 |
| 学期课程修读规划 | PARTIAL | 独立 Planner 金标通过，既有 Native 规划回归覆盖；最终真实模型调用待验。教学班缺失时保持 UNKNOWN。 |
| 学业风险分析与情景模拟 | PARTIAL | 风险浏览器工具与现有模拟隔离回归通过；真实模型对进度、负担、目标及风险的综合解释待验。 |
| 多轮对话及可信长期记忆 | PARTIAL | 路径目标调整与既有 PB-06 生命周期回归通过；最终真实 Qwen 多轮与记忆验收待验。 |

正式盲评成绩留空。恢复账户后需用当时固定的统一 SHA 执行独立题集。既有 [PB-06 独立于自然语言的确认链路](member4-pb06-acceptance.md) 和 [Native grounding 验收](agent-native-grounding-acceptance.md) 提供历史证据。

## 回归结果

- Python 全量 588/588，见 [pytest 输出](../../artifacts/system-v1/academic-capabilities/pytest.txt)。
- Planner 独立金标 14/14，见 [评测输出](../../artifacts/system-v1/academic-capabilities/planner.txt)。
- [Vue 构建](../../artifacts/system-v1/academic-capabilities/vue-build.txt)成功，[Vitest](../../artifacts/system-v1/academic-capabilities/vitest.txt) 9/9。[Edge 套件](../../artifacts/system-v1/academic-capabilities/playwright.txt) 10 通过，2 个需后端专门配置的场景跳过。账户失败单独通过上述真实浏览器请求验证。
