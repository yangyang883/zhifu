# System-V1 联调入口

当前开发模式使用独立 SQLite 文件和一个固定的隔离测试身份。服务端通过 Bearer 凭据映射至服务端创建的学生。缺少显式开发配置时，业务接口返回 503。模型为真实 IntentParser 的 Mock 模式，使用明确的输入夹具。规划结果来自组员 4 的真实枚举求解器和合成课表。

```powershell
python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
$env:PATHPILOT_IDENTITY_MODE = 'isolated-dev'
$env:PATHPILOT_DEV_DB = Join-Path $PWD 'workflow-local.sqlite'
$env:PATHPILOT_DEV_TOKEN = [guid]::NewGuid().ToString('N')
python -m backend.app.business_http --db $env:PATHPILOT_DEV_DB
python -m uvicorn backend.app.business_http:app --host 127.0.0.1 --port 8000
```

另开终端运行 HTTP 验证脚本即可复现完整的请求序列及规划 JSON。

```powershell
python -m scripts.verify_system_workflow_http
```

前端使用 Node.js 和 `npm ci`。在 `frontend` 目录运行 `npm run dev`，通过 Vite 的 `/api` 代理连接 8000。仅在本机开发浏览器设置 `sessionStorage.setItem('pathpilot-dev-token', '当前本机开发 token')`，然后选择后端模式和合成方案。发送“请规划下学期”。前端先创建会话，后续通过会话读取当前状态版本。凭据保留在当前浏览器会话中。

| 请求 | 行为 |
| --- | --- |
| GET /health | 服务探活 |
| GET /curricula | 隔离测试方案目录 |
| POST /sessions | 创建受当前身份约束的会话，返回 session_id 和 state_version |
| GET /sessions/{session_id} | 读取当前会话和版本 |
| POST /chat/turn | 使用 RC4 请求及响应。请求体传 message 和 session_id，头部传 X-State-Version。 |

成功响应包含 intent、planning 和规则缺口。错误包括缺凭据 401、会话越权 403、状态版本冲突 409。原演示模块 `backend.app.main` 仅保留用于历史契约回归。

- 组员 1 使用 ChatContextBuilder 构造服务端上下文，再经 MockIntentGateway 调用真实 IntentParser。接入实际 Provider 时继续沿用同一可信上下文和投影。
- 组员 2 使用通用导入器提交带全键、PDF 证据、课程目录、规则及覆盖缺口的目标学院数据。审核服务需接收可信学生 ID、完整 CurriculumKey、修读记录、目录及适用规则，返回 RC4 CreditAuditResult。毕业规则或互认缺失时保留 UNKNOWN，沿用 recognized_credit_totals 已实现的核验记录汇总。
- 组员 4 使用 planning_workflow 构造的 PlanRequest 和 CurriculumContext，保留 confirmed preference 到 SoftPreferences 的映射。输出通过既有 planning_payload 作全键校验。
- 组员 5 使用上述业务入口及 artifacts/system-v1/workflow-http.json。毕业审核缺口显示为 UNKNOWN。正式确认、切换和回滚暂未开放。
