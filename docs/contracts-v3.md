# V3 初始接口

以 backend/app/contracts/v3.py 和 /openapi.json 为当前接口定义。

- GET /health 返回服务状态。
- GET /curricula 返回演示培养方案键。
- POST /chat/turn 接收 message 和可空 curriculum，返回 status、curriculum、coverage、message、plans、issues。
- 培养方案按 cohort、major_code、program_track、curriculum_id、curriculum_version 完整匹配。缺失或无法匹配时返回 clarify，方案键为空，计划和规则问题列表为空。
- 当前覆盖状态为 PENDING。正式覆盖由两届适用方案名录和核验来源确定。
- 学籍、课程、状态变更、记忆和规划完整模型由各模块负责人在 D1 共同确认。
