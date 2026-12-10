# 组员5｜开放式学业 Agent 工作台

开发分支为 feature/member5-agent-workspace。采用组员3本地最终集成提交 `6de5222d581e7ef585a3e2bc24e092179653de88` 及其 RC4 契约。重新 fetch 后核对的远程统一集成分支仍指向 `3c920940965fc42fed69bd7385812d800dcc28d6`。交由组员3统一集成。

## 接口适配

| 入口 | 工作台行为 |
| --- | --- |
| GET /curricula | 读取当前学生绑定的培养方案 |
| POST /sessions | 建立独立会话，使用服务器返回的状态版本 |
| GET /sessions/{id} | 校验会话和培养方案，读取最新审核或规划快照及待确认或已确认的记忆 |
| POST /chat/turn | 提交原文、会话和完整培养方案键，携带 X-State-Version。依据服务器结果展示回答、澄清、错误、证据和工具输出 |

- Markdown 禁用原始 HTML、图片和危险链接。官方来源编号、文件和物理页以及课程附录目前随 message 返回。符合后端公布格式的附录进入证据展开区或课程卡。模型分析和推荐理由保留在正文。
- 规划与审核分别展示。看板标记回合、培养方案与状态版本、数据覆盖、模拟和可确认条件。普通咨询、澄清与错误保留上一规划为历史。在审核成为服务器最新快照时，同一标签页刷新后由服务器校验会话及学生，恢复上一规划为只读历史。
- 后端提供待授权提案。正式确认及回滚读取服务器 plan 回执，切换成功后校验新的受信会话，记忆以服务器重新读取后的状态为准。情景结果保持只读。旧培养方案及迟到响应不能更新当前视图。
- 本地演示仅响应明确的示例按钮。正式目录、覆盖等级、合成学籍和模拟标识分别展示。后端连接错误留在真实连接模式。

## 验收

| 验收项 | 结果 |
| --- | --- |
| Vitest | 9 项通过 |
| TypeScript | npm run typecheck 通过 |
| Vite | npm run build 通过 |
| Mock 和端点拦截 Playwright | 9 项通过，含演示边界、端点错误、迟到响应、可信切换回执、Markdown 转义、来源展开、手机和超宽布局 |
| 真实 HTTP Playwright | Edge、Vue、Uvicorn、文件型 SQLite。分别使用合成目录和正式导入的 Phase 2 2024 级数据科学与大数据技术目录。两者均为后端 Mock AI。覆盖规划、约束修改、审核或审核缺口、刷新及候选门禁 |
| Qwen 模式故障 | Edge 连接真实 Uvicorn。未配置 Qwen 凭据时 HTTP 503，前端保留连接后端模式并显示错误 |
| 真实 Qwen 成功链路 | 当前环境缺少 Qwen 凭据。组员3此前还记录了上游 Arrearage。开放问答、课程与推荐、自然过渡、澄清、跨会话记忆及正式动作仍需以可用真实模型验收 |

[桌面截图](../artifacts/member5-workspace/http-desktop.png) · [移动端截图](../artifacts/member5-workspace/http-mobile.png)。截图来自实际 HTTP、Phase 2 目录和 Mock AI。

运行 `npm ci`、`npm test`、`npm run typecheck`、`npm run build` 和 `npm run test:e2e`。真实 HTTP 验收按[组员3启动说明](../docs/integration/agent-system-final-acceptance.md)启动 Uvicorn，沿用隔离开发令牌 `PATHPILOT_DEV_TOKEN`，在 frontend 目录执行 `npm run test:e2e -- e2e/business-http.spec.ts`。设置 `PATHPILOT_E2E_BACKEND=mock` 运行 HTTP 业务验证，或用 `qwen-unconfigured` 验证 Qwen 模式缺配置时的故障。Vue 测试端口为 5185，代理目标为 8000。测试截图输出到 test-results/。

## 已知限制

- 当前会话接口只返回最新快照和记忆。完整聊天记录、正式历史版本列表、实时工具执行事件、独立的结构化课程详情和证据端点尚未开放。刷新会恢复服务器会话上下文，聊天消息区从本次页面加载起展示。回滚需要提供目标版本。
- 官方目录缺少必要先修、排课或修读证据时，候选仅供参考。审核覆盖等级与模拟标记使用服务端原值。审核接口当前没有完整分类学分数值，可查看规则原文与依据。
- 开发连接使用隔离身份，生产教务登录仍待接入。
