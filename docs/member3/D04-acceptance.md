# D04 会话编排验收

本轮以 RC4 d0a0d4f4df621ac7dc316fc961d460660d08c86b 和 Phase 1 暂存基线 2facdc8 为基础，选择性接入组员 1 的 AI 交付 5fc1a8f。正式兼容报告保留在组员 1 的原位置。

在 D02 初始化后调用 migrate_conversation，再用 AgentOrchestrator(db, MockIntentGateway()).turn(...)。调用方提供受信任学生、会话与读取时的状态版本。迁移 004 保存会话轮次、白名单局部状态和待澄清目标，最近历史最多八条。真实规划引用由 PlanRepository 读取。SWITCH 的完整目标由目录确定，待补充字段按轮保存，确定目标后仅返回待确认提案。合成目录只对 Mock 接受。取消和过期澄清会使旧目标失效。

tests/test_d04_orchestrator.py 覆盖 SQLite 文件重开六轮、真实组员 1 Mock 解析和投影、状态修改、目标补全、取消、双学生隔离及双连接版本冲突。真实 HTTP 快照复验原 RC4 聊天接口。D04 入口目前是后端服务函数，生产 HTTP 身份中间件和 Qwen 执行元数据贯通仍待接入。正式换方案和规划及记忆生命周期动作继续按后续阶段实现。

Phase 1 交付 4ad6fde 包含两届六套英语学院目录。六套 ENG186 记录均包含 ENG185。新版是 RC3 候选格式，直接提交当前 ImportBundle 会因外层协议、证据及字段格式被拒绝。此前隔离暂存验收仍适用于旧版样例，当前版本正式导入待适配与逐条证据复验。正式目标学院目录仍待交付。

RC4 冻结矩阵中组员 1 已提交针对相同 SHA 的 COMPATIBLE 报告。组员 2、4、5 同 SHA 的确认待收集。组员 3 的独立复验与全量测试见 artifacts/member3-d04。
