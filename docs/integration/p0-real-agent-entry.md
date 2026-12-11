# P0 真实 Agent 入口验收

## 根因与修复

旧默认值让 Vue 在没有 `VITE_API_MODE` 时进入本地模拟。导致截图提示的代码是 `frontend/src/mocks/chat.ts`，工作台进入模拟且使用自由输入时才会调用它。根目录 README 又把 8000 端口指向 D01 演示应用。业务入口 `backend.app.business_http:app` 原本已经有原生 Runtime，但没有设置 `PATHPILOT_AI_MODE` 时也会使用 Mock。

默认路径已改为 Vue → Vite 同源 `/api` → `127.0.0.1:8000` → FastAPI 业务入口 → 原生 Runtime → Qwen。开发身份通过网页输入测试令牌，单一可信培养方案会自动选中。真实页面拒绝演示回复和演示历史快照。缺少配置、令牌、业务接口或 Qwen 账号服务时会给出恢复提示。开发演示仍可明确选择。

Runtime 可以零工具回答，只有真实 Planner 结果能填充规划栏。课程与培养方案工具由服务器绑定完整方案键。检索结果附带已知语料范围和数据缺口。专项政策通知尚未收录，因此培养方案检索不能证明任何专项政策条件。组员 1 的正文课程代码校验已接到原生 Runtime，再由模型证据复核检查段落。没有为具体提问添加路由或答案。

## 本次真实浏览器实验

2026-12-10，用全新 2025 级合成学生库、Vue、Uvicorn、Edge 和真实 DashScope 接口进行。输入一般知识、专项政策、官方课程、复杂规划和引用前文的追问。未设置前后端模式变量，通过默认入口开始，在网页完成开发令牌输入并自动绑定唯一培养方案。

五轮 HTTP 请求均到达原生 `QwenProvider.chat_tools`。每一轮上游为 HTTP 400 `Arrearage`，业务接口保留相同请求 ID 并返回 RC4 的 HTTP 503 `SERVICE_UNAVAILABLE`。浏览器继续显示连接后端与恢复提示，没有助手模拟回复。SQLite 学业版本为 0，未保存失败回合、规划看板、正式规划或记忆。因为上游没有返回模型决策，本轮真实专业工具执行数为 0。

- PASS：实际浏览器到真实 Qwen 的入口、请求与日志关联、故障可见性、无模拟回退和无业务副作用。
- PARTIAL：本地回归覆盖纯咨询、工具证据、规划门禁和多轮状态。此前模型替身轨迹可验证专业工具运行，独立的真实 Qwen 输出质量仍待复验。
- BLOCKED：真实模型回答成功、真实多工具与多轮验收，以及独立成员未知题目。账号恢复后需重新验收。
- 本次回归结果列在文末。

## 集成基线

本次获取的最新远端集成为 `252bb2cf04205991a30b2f75d11b6b25ae58bcfe`。合入了草稿持久化，并将正式确认和回滚接到现有两步授权事务，回滚生成新版本。合入 `b05bdcf2a2a704f48d4714a26f46ea01f19ad39d` 的模型接地增量和工作台，以及 `f5c41c7f71a40a40907b6042402058fc367940a5` 的 Planner 交付。RC4 标签仍为 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`，公开聊天契约保持原字段。

## 回归结果

Python 581 项通过。锁文件安装、前端构建和 Vitest 9 项通过。Edge 自动化 10 项通过，另有 2 项需指定后端环境的测试跳过。真实浏览器验收单独在实际 Qwen 环境运行，记录见 [浏览器聊天请求](../../artifacts/system-v1/p0-real-entry/p0-browser.json)、[模型调用](../../artifacts/system-v1/p0-real-entry/qwen-native.log)、[界面截图](../../artifacts/system-v1/p0-real-entry/p0-policy.png) 和 [数据库状态](../../artifacts/system-v1/p0-real-entry/agent-state.json)。
