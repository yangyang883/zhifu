# 前端调整记录（2026-12-16）

依据 `前端的调整.docx` 的四项要求，在独立分支 `feature/member1-frontend-layout` 完成，未改动后端业务逻辑、`main`、D10 冻结基线或 RC4 Tag。

## 对照改动

| 文档要求 | 实现 |
| --- | --- |
| 边栏的隐藏：设置一个可以隐藏的按键 | 侧边栏品牌行右侧新增折叠按钮（`PanelLeftClose`）；隐藏后顶栏左侧出现展开按钮（`PanelLeftOpen`），状态保存在 `localStorage['pathpilot-sidebar-hidden']`。移动端（≤960px）仍使用原有抽屉式导航，不显示折叠按钮 |
| 这里去掉，右上角 | 删除顶栏右侧的“已选后端模式 / 连接后端”状态与下拉选择以及旁边的帮助按钮；默认仍连接后端，本地演示改由地址参数 `?mode=mock` 进入（`?mode=api` 显式指定后端），帮助入口保留在侧边栏底部 |
| 把右边的内容整理成单独的界面放在左边边栏 | 原右侧“我的规划看板”（修读建议、学分进度、规则检查、我的记忆）改为独立页面 `view='board'`，入口是左侧导航「我的规划看板」；对话页只保留对话。手机端底部页签「规划对话 / 方案与学分」同步切换同一视图；点击看板内的“申请确认”“开始规划”等会回到对话页显示提示词，看板页面板宽度自适应并保持卡片最大宽度居中 |
| 把那些 AI 味很重的东西去掉 | 去掉对话页 `Sparkles` 图标与“从想法，到下一步”、首屏 `HELLO, EXPLORER` 与“每一步，都朝着你的方向。”、彩色建议图标与“让规划更懂你”“每条建议，都应有据可查”等宣传文案；去掉侧边栏“智辅AI学业顾问”“同学，你好 / 一起规划下一步”、快照空态“让每次思考都有迹可循。”、记忆空态“你的习惯，值得被记住。”、看板底部“规则有来源，偏好可管理，过程可追踪。”以及关于弹窗的“让学业规划，更清楚一点。”。文案改为功能性说明，首页建议按钮改为纯文字列表 |

## 改动文件

- `frontend/src/views/Workbench.vue`：侧边栏折叠、移除顶栏模式切换、看板独立视图、页面文案精简
- `frontend/src/stores/workbench.ts`：支持 `?mode=mock|api` 选择模式
- `frontend/src/components/AppIcon.vue`：补充 `PanelLeftOpen` 图标
- `frontend/src/style.css`：折叠状态、独立看板页面与响应式样式（追加规则，未改动原有样式主体）
- `frontend/README.md`：更新模式入口与导航说明
- `frontend/e2e/workbench.spec.ts`、`business-http.spec.ts`、`live-intake.spec.ts`、`decision-audit.cjs`：改用 `?mode=mock`，补侧边栏折叠与看板导航用例，真实流程脚本在进入看板交互前先切到对应视图

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `npm run typecheck`（vue-tsc） | 通过 |
| `npm run build` | 通过（1603 modules，dist 正常生成） |
| `npm test`（Vitest） | 10/10 passed |
| `npx playwright test e2e/workbench.spec.ts` | 11/11 passed（含新增的侧边栏折叠与看板独立视图用例） |
| 真实浏览器 core 流程（隔离库 + 真实 Qwen，Edge） | 7 轮全部 `source=qwen`、`status=ok`；看板页对比弹窗正常打开；第 6 轮 2 套 12 学分方案、第 7 轮 2 套 15 学分方案 |
| Python 全量回归 | 见本次提交说明（810 passed） |

证据与截图仅保留在本机 `.venv/acceptance-frontend-layout/`（已忽略，未提交）。

## 说明与限制

- 顶栏不再提供模式切换，是按要求移除；测试与演示通过 `?mode=mock` 显式进入。
- 看板页使用 `v-show` 保留 DOM，因此切换培养方案时的过期响应拦截、隐藏状态下的文本断言与既有测试语义保持一致。
- 侧边栏折叠状态按浏览器持久化；移动端抽屉导航不受影响。
