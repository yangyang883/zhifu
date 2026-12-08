# D06 业务闭环阶段验收

基于 integration/system-v1 的 0b9321f1bcb5dc2aea081db73c0efba1cb2fad80 开发。保留 Phase 2 的 14 套方案及 985 条课程，RC4 标签保持 d0a0d4f4df621ac7dc316fc961d460660d08c86b。本轮未重复导入开发。组员 4 的历史观察基线为 8fbd768。

| 项目 | 状态 | 实际验证 |
| --- | --- | --- |
| 硬学分链路 | PASS | 受控中文解析复用 constraints.credit_bounds 和 StateDelta，求解开启信用区间硬核验。合成课表测试覆盖软目标、6–8、3–3、上限 16、仅取消上限、非法区间无状态写入。 |
| 目标学院规划 | PASS | 同一真实 HTTP 会话中，两条 6–8 候选均为 8 学分，两条固定候选均为 3 学分。缺少先修和教学班继续呈现 UNKNOWN。 |
| MemoryGuard | PARTIAL | 明确类型的目标学分、早八及周五偏好映射到求解输入。类别映射仅采用目录确切类别。当前组员 4 求解器没有课程类别评分项，AI 也没有相应长期偏好键。四类评分端到端对比尚未完成。 |
| 同一记忆 ID 生命周期 | BLOCKED | D05 仍拒绝 Mock 候选进入正式有效记忆。同一个隔离模拟作用域内的记忆授权、跨会话和排序验收待组员 1、3、4。 |
| 正式切换、规划确认及回滚 | BLOCKED | 组员 3 尚未完成正式切换执行及可信候选与历史版本事务写入。确认和回滚仍沿用此前的安全拒绝。 |
| 模拟隔离 | PARTIAL | “如果下学期少修3学分”调用真实审核及组员 4 情景求解，返回差异、模拟身份和空 state_delta，HTTP 复核状态版本不变。尚未完成排除课程、类别偏好和所有正式记录的事务对照。 |
| HTTP | PASS | 复用 /chat/turn。请求保留服务端会话 ID 和 X-State-Version，非法区间返回 clarify。 |
| Qwen | BLOCKED | Provider 检查发现本地缺 URL、模型及密钥配置。真实调用 0。 |
| 数据 P1 | 未执行 | 目标学院提取残片与小时、学期字段逐项审计待组员 2、3。 |

本轮仅对明确匹配的中文学分句型做确定性解析。软目标仍通过 AI 意图解析。未覆盖的自然语言硬约束表达尚需扩展及联验。

按 system-v1-api-handoff.md 启动，初始化使用 --phase2。先 POST /sessions，再使用返回的 session_id 向 /chat/turn 发送请求。每次状态变更后 GET /sessions/{session_id} 取得版本。实际响应与状态见 artifacts/system-v1/d06-closure-http.json，可使用 python -m scripts.verify_system_workflow_http --phase2 --credit-limits 复验。JUnit 式接口测试及网络复验分别用于验证完整合成课表和目标学院课表。

回归及规划评测日志见 artifacts/system-v1/d06-closure-pytest.txt 和 d06-closure-planner.txt。正式验收仍为 PARTIAL，RC4 仍为候选。
