# 智辅 PathPilot · 前端真实联调版

Vue 3 + TypeScript + Vite。该版本以 D06-D07 真实 HTTP 工作流为优先入口；Mock 演示必须由用户在页面右上角显式选择。

## 1. 启动真实后端

在仓库根目录的 PowerShell 终端执行：

```powershell
python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
$env:PATHPILOT_IDENTITY_MODE = "isolated-dev"
$env:PATHPILOT_DEV_DB = Join-Path $PWD "workflow-local.sqlite"
$env:PATHPILOT_DEV_TOKEN = [guid]::NewGuid().ToString("N")
$env:PATHPILOT_AI_MODE = "mock"

# 初始化目标学院 Phase 2 数据；使用新的 SQLite 文件。
python -m backend.app.business_http --db $env:PATHPILOT_DEV_DB --phase2

# 启动真实 Uvicorn。
python -m uvicorn backend.app.business_http:app --host 127.0.0.1 --port 8000
```

请保留终端中的 `PATHPILOT_DEV_TOKEN`，不要提交到 Git，也不要发送给他人。

## 2. 启动前端

另开终端：

```sh
cd frontend
npm ci
npm run dev
```

打开 Vite 提供的本地地址，在右上角点击「连接设置」，粘贴刚才生成的 `PATHPILOT_DEV_TOKEN`，然后点击「检查服务并读取真实目录」。

凭据仅保存在当前浏览器标签页的 `sessionStorage`，不写入 `.env`、`localStorage` 或源码。`/api` 由 Vite 代理到 `http://127.0.0.1:8000`。

## 3. 当前后端已登记的端到端场景

隔离开发 HTTP Parser 当前只登记了有限的 Mock 样例文本，页面的 API 快捷入口会使用已登记的原文：

1. `请规划下学期`：创建会话并请求规划。
2. `查学分`：请求结构化学分审核。
3. 首轮规划返回候选后，点击「改为12学分并重新求解」，发送 `改为12学分`，同一会话会先读取最新 `state_version` 再提交第二轮请求。

不要把这些 Mock Parser 场景描述成真实 Qwen 推理。若设置 `PATHPILOT_AI_MODE=qwen`，还需在本机配置 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY`；未配置时后端按契约返回错误，前端不会自动回退到 Mock。

## 4. 前端的真实性边界

- 真实模式默认启用。`GET /curricula` 失败、401、403、409、422、503 或网络错误只显示安全错误，不会自动加载演示目录或演示候选。
- 培养方案目录只显示后端实际返回的完整五字段键。当前隔离身份返回几项，界面就显示几项；不会把 Phase 2 的 14 套入库清单伪装成当前 API 都可选。
- 会话通过 `POST /sessions` 创建；后续轮次先 `GET /sessions/{session_id}` 读取当前状态版本，再调用 `POST /chat/turn` 并传 `X-State-Version`。
- CreditAudit 卡片显示 `coverage`、PASS/FAIL/UNKNOWN 规则计数、数据缺口、证据引用和 `simulated` 标识。接口未返回分项学分总量时，不会推算学分进度。
- Planner 卡片显示 `planning_status`、候选、UNKNOWN、求解告警、`is_simulated` 标识和会话版本。课程目录接口未提供课程名称/单门学分时，按课程代码展示，不编造名称。
- 正式方案确认、服务端历史回滚、记忆确认/删除/评分生命周期及课程档案提交仍未接入；界面保留禁用态或待接入说明。本机快照不等于服务端历史。

## 5. 明确的验收状态

本源码包完成了前端 API 层、连接凭据入口、真实模式默认行为、审核/求解状态展示和第二轮求解入口的代码改造。

**本包生成时没有在当前环境中重新启动 Uvicorn、执行 npm build 或真实桌面/移动浏览器验收。** 不应将仓库中已有的历史测试记录误认为本次前端修改后的新验收证据。请按下面命令在你的开发机验证：

```sh
npm run typecheck
npm test
npm run build
npm run test:e2e
```

真实浏览器验收时请分别检查桌面宽屏与 390px 移动视口，确认 Network 面板中存在 `GET /curricula`、`POST /sessions`、`GET /sessions/{id}`、`POST /chat/turn`，并保存真实响应与截图。
