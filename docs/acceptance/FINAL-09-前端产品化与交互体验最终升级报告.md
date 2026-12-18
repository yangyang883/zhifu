# FINAL-09 前端产品化与交互体验最终升级报告

基于 FINAL-08C 最新 HEAD，仅改 Vue 前端，未改后端业务/框架/契约/推荐算法/MemoryGuard/Planner/CreditAudit。

## 整体视觉改进
- **布局**：主区域改为单一 flex 滚动容器，顶部紧凑化；对话视图由"预留空看板列 + 偏窄正文"改为单列 + 900px 居中阅读栏。1366×768 下输入框从完全在视口外变为完整可见，无双重滚动。
- **首页**：改为产品化空状态——"你好，今天想聊聊你的学业吗？"、绑定信息徽章、2×2 快捷入口（探索方向/课程推荐/学期规划/学业进度），均接入真实 prompt；长期偏好入口移入可展开区。
- **培养方案栏**：压缩为紧凑工具栏，去除"正式目录项/完整方案键/内部版本标识"等术语，改为"官方来源已核验 · 培养规则部分覆盖"三类可区分状态。
- **推荐卡片**：由高密度单行堆叠改为层级卡片（序号 / 课程名 / 代码·学分·类别 / 推荐理由 / 关联能力 / 修读提醒），数值分数与内部诊断仅保留在可展开依据。
- **来源标签**：按实际模型调用数显示智能回答/官方资料查询/系统计算/系统回答，零调用不再标 Qwen。
- **可解释性**：学习路线改纵向时间轴；免责提示去重；正文与卡片分工更清晰。

## 实际修改文件
`src/views/Workbench.vue`、`src/components/AgentAnswer.vue`、`src/components/MajorPicker.vue`、`src/style.css`、`e2e/workbench.spec.ts`、`playwright.config.ts`；新增 `scripts/replay-capture.cjs` 与 `screenshots/{before,after}/` 同视口截图。未改后端、`main`/D10/RC4，`publish_server.py` 保持未跟踪。

## 修改前后截图
`frontend/screenshots/before/` 与 `after/`，覆盖 1366×768、1440×900、1920×1080、移动端及看板/对比，共 62 张。关键对比：1366 首页输入框由不可见→完整可见；推荐由文字堆叠→层级卡片；顶部与方案栏占高明显下降。

## 验证结果
- Vue 类型检查：通过。生产构建：通过（vite 6.4.6）。Vitest：10/10 通过。
- Playwright：11 通过、8 跳过（live/HTTP 用例需真实后端环境）。
- 真实数据回放：用 final08c/final08b 脱敏验收记录经 API 拦截回放，覆盖首页/对话/课程查询/推荐/来源展开/看板/对比/档案/移动端；三种桌面视口 + 移动端均无横向溢出、输入框完整可见。
- 真实 qwen-plus：公网 3 轮均 HTTP 200，`trace.build=349136cf…`（与提交一致），分别命中 search_courses / recommend_courses / 纯咨询，回答与工具真实。

## 剩余限制
- 首页快捷入口在 1366×768 下第二行卡片贴输入框上沿，完整可见但较紧凑；更窄高度需轻微滚动。
- live/HTTP 类 Playwright 用例因隔离环境依赖跳过，未在本轮执行。
- 诊断信息（PID/build/token 等）保留在折叠区，符合约束。

## 交付状态
- 提交 SHA：`349136cf800261ea4c28df013f717ce589dd05bc`
- 部署产物：本地与新部署 dist 均为 `index-B7M3x03W.js`，公网实测 build 与提交一致。
- 访问地址：`https://a3b1c9ed9abe7d052.app.workbuddy.host/?sharecode=6GG6BTBUXS`
- 未推送、未合并 main。
