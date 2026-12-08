# D06/D07 阶段验收

保留 Phase 2 集成 8ac78a7eb70fbf1f0ecf0032b110a845b6cfe34a。14 套、985 条的入库证据见 phase2-target-colleges-acceptance.md。成员来源为 AI 9939e816ea228c21d0701bacf3f9e01dc3c33069、数据 a4f0a734e660198116d58bdbd472b65982112261、规划 c08a503bcb6891d6508be5d9cf35b0143fbcc238。

- Q1 保守拒绝无依据渠道记录，VERIFIED 才计入核验学分。
- Q2 保留内部无损导出，7 项规划和 5 项情景辅助字段保留在内部。
- Q3 保留三个兼容入口及 ScopeError 桥接。
- Q4 3ef50491df46a3d9f798b4a040ccb287c4c64a06 是历史规划头，0278d48382c0685cb9d9108b2a13f8c81cd7a34a 可由本地 Git 解析。当前规划头为 c08a503，RC4 标签仍为 d0a0d4f4df621ac7dc316fc961d460660d08c86b。
- Q5 当前拒绝无持久化可信候选的正式确认及回滚，合法写入流程待验收。

审核兼容结构化先修，回归覆盖 PASS、FAIL、明确无先修、未提及 UNKNOWN 和跨版本拒绝。按完整键核对审核补充件中的数值与已暂存规则。按届验证通识 PDF 哈希并标明分类缺口。学生实践和通识认证事实入口仍缺。

真实 Uvicorn 复验走 Phase 2、SQLite、Mock Parser、实际审核及求解。测试覆盖第二轮目标学分修改和会话版本更新。复验记录在 artifacts/system-v1/d06-d07-*。规划评测 14/14。

组员 5 沿用 system-v1-api-handoff.md，初始化加 --phase2。真实 Qwen 启动设置 PATHPILOT_AI_MODE=qwen，并通过本地环境设置 QWEN_BASE_URL、QWEN_MODEL、QWEN_API_KEY。缺配置返回 503，无 Mock 回退。本机探针 check 缺少三项，dry-run 通过，真实 D07 系统调用 0 次。

Parser 现在能取得唯一可用的非模拟记忆。组员 1、3、4 仍需联验同条记忆全生命周期及评分变化。正式切换、合法确认、回滚、模拟事务隔离及事实声明仍待组员 3。组员 5 浏览器联调待执行。RC4 仍为候选。
