# 组员 4 交付与 PB-06 验收

## PR 复核

[PR #1](https://github.com/yangyang883/zhifu/pull/1) 的实际源分支是 `feature/member4-final-delivery`，源提交为 `f5c41c7f71a40a40907b6042402058fc367940a5`。目标是 `feature/member4-agent-planner-support`，目标提交为 `1e64a6b3cb9c60c5ef8888a56106294f4216de99`。检查时 PR 为打开状态。该 PR 的目标与统一集成分支不同。

相对目标分支的三个提交只改动 `docs/member4/`、`eval/member4/` 下的七个文件。相对统一集成基线 `252bb2cf04205991a30b2f75d11b6b25ae58bcfe` 的四个待合入提交也只涉及上述目录。开发分支此前已通过 `2d8d850` 合入完整成员交付，本轮沿其谱系整合，无需重复 cherry-pick。公共 RC4 契约没有改动。

## 故障与修复

组员 4 在 6 案例 32 轮真实 DeepSeek-chat **公开非盲评预演**中记录了 PB-06。该记录的旧运行时为 `6de5222`。同一句话在真实 HTTP、Edge、文件 SQLite 以及固定模型替身上重放，旧编排器返回 HTTP 200、`PREFERENCE_UPDATE`、一条 `pending` 与“已记录本轮请求。”，`business_action` 为空。浏览器显示待确认记忆，但尚无直接授权按钮。

根因位于 `6de5222:backend/app/orchestrator.py:289、350` 的 `AgentOrchestrator.turn`。Native 的 `propose_action(MEMORY_CANDIDATE)` 正常交给业务管线。旧管线只为已经解析成 `CONFIRM_MEMORY` 的独立操作签发授权。新建候选路径持久化了对象并填充 `memory_candidates`，没有为该对象建立授权提案。Native 普通回答的 grounding、REVIEW 和裁剪没有接触服务器授权凭据。旧 HTTP 序列化保留了对象，但无动作可传，前端依赖旧式动作加消息匹配，无法直接授权。

现在，单条合法长期记忆候选和确认提案在同一 SQLite 事务中提交。聊天使用 RC4 既有 `intent.business_action` 回传对象，凭据在已有的认证会话视图 `GET /sessions/{id}` 的可选 `memory_authorization` 中返回，附 `Cache-Control: no-store`。这是会话业务视图的最小扩展。旧显式授权入口保留其兼容提示。前端可在刷新后恢复授权状态。只有用户点击或显式提交凭据才会确认。日志只记录请求 ID、工具、候选数量和授权是否存在。

JSON 兼容路径的可选自然语言说明仍执行 grounding 和证据复核。复核拒绝或发生上游错误时丢弃说明，已校验的业务提案继续独立处理。多条候选仍由用户明确指定单个对象。取消不会确认 pending 记录。事务、范围、版本、过期、重放、模拟限制继续由现有 MemoryGuard 校验。

## 证据与状态

| 项目 | 结果 |
| --- | --- |
| PR 内容与谱系 | PASS。复核 4 个待集成提交，原成员业务、测试和公共契约零变化 |
| PB-06 前后 | PASS（模型替身）。旧编排器 HTTP/Edge 重放与修复后的实际响应存档 |
| 响应中断恢复 | PASS（模型替身）。在服务器 HTTP 200 后主动丢弃浏览器响应，刷新恢复同一候选的确认按钮，授权后状态版本为 1，只有 1 条正式记忆 |
| 长期记忆完整生命周期 | PASS（模型替身）。Native 路径生成真实 pending，取消后旧凭据失效，重新签发并确认同一对象，重复提交无副作用。新会话读到同一 ID，真实 Planner 计入课程分组偏好；删除后再次规划不再出现该评分 |
| 评测汇总 | PASS。合成 CLI 和回归覆盖失败、缺失、BLOCKED、同一模型去重、冲突重复拒绝及多模型隔离。通过率分母为有效评分的通过与失败回合 |
| 回归 | PASS。Python 586 项，生产构建和 Vitest 9 项，Edge 10 项通过、2 项按环境跳过。Planner 固定金标准 14/14 |
| 本机真实模型与正式盲评 | BLOCKED。当前 Qwen 极简原生探针 HTTP 400 `Arrearage`。本机未获得 DeepSeek 复验配置。组员 4 的公开预演作为历史真实模型证据。本轮未填报正式盲评成绩 |

浏览器 JSON、前后截图、脱敏 Runtime 日志和数据库状态见 `artifacts/system-v1/pb06-memory`。真实模型独立复验应从统一集成提交开始。
