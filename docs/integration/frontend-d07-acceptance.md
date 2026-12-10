# D07 组员五前端联调验收

- 交付分支 `codex/member5-d07-frontend-integration`。
- 后端基线 `f8c391b720477157cabf01c314800907a068fb70`。前端上轮提交 `3f9e50d1240d9c38a285d18e09a5a4640bd049fc`。
- 本轮范围为现有工作台的联调与验收。长期发展时间轴、独立风险页及导出功能暂缓。

## 本轮修改文件

| 文件 | 修改 |
|---|---|
| frontend/src/stores/workbench.ts | 以请求版本和本轮已应用变更记录候选版本，重新读取会话验证当前版本。兼容旧缓存，将旧候选保留为只读直到有可信版本 |
| frontend/src/api/client.ts | 区分 502/504，支持网关非 JSON 错误，聊天请求允许更长等待 |
| frontend/vite.config.js | 支持指定本地代理目标，避免同机端口冲突 |
| frontend/e2e/workbench.spec.ts | 模拟 502/504，校验旧候选仍可查看且正式确认保持禁用 |
| frontend/e2e/real-backend.spec.ts | 真实 Uvicorn 多轮验收与证据输出，真实 Qwen 场景可通过环境配置启用 |
| frontend/README.md | 更新真实模式复现说明 |
| docs/integration/frontend-d07-acceptance.md | 验收矩阵、接口和复现命令 |

## 浏览器环境与结果

2026-12-10，8 项单元测试、TypeScript、生产构建及 7 项 Playwright 通过。

| 用例 | 数据来源 |
|---|---|
| 规划、偏好、培养方案切换 | 浏览器本地演示 |
| 手机布局和结果页签 | 浏览器本地演示 |
| 503 与无演示回退 | Playwright 拦截目录 HTTP |
| 澄清、旧候选、刷新、502/504 | Playwright 拦截 HTTP，含模拟的 Qwen 来源字段 |
| 桌面截图 | 真实 Uvicorn 目录请求，未登录，无模型调用 |
| 超宽屏、院徽与右侧边界 | 真实 Uvicorn 目录请求，未登录，无模型调用 |
| D07 规划、版本、刷新和重新打开 | 真实 Uvicorn + 后端 Mock 解析器，软目标 18→12 |

原先 5 项 E2E 的口径为两项本地演示、一项目录错误拦截和两项版式检查。上述 7 项是常规验收；真实 Qwen 复验单独运行，结果见下文。

D07 团队 [真实 Qwen HTTP 存档](../../artifacts/system-v1/d07-stability-after.json) 来自后端探针。

### 百炼真实浏览器复验

使用默认百炼接口和 `qwen-plus`，在前端代码提交 `4484dddd63ca961e70b4ccdb360b99a56b55e017` 上单独运行 Playwright D07 用例，1 项通过。六轮均经真实 Uvicorn 调用真实模型，HTTP 均为 200。

| 浏览器操作 | 实际 Planner 输入 | 会话版本 | 结果 |
|---|---|---|---|
| 尽量修 18 学分 | 软目标 18 | 0→1 | 2 个候选 |
| 改为 15 学分 | 软目标 15 | 1→2 | 2 个候选 |
| 必须修 6–8 学分 | 软目标 15，硬区间 6–8 | 2→3 | 2 个候选 |
| 固定 3 学分 | 软目标 15，硬区间 3–3 | 3→4 | 2 个候选 |
| 撤销硬限制 | 恢复仅软目标 15 | 4→5 | 2 个候选 |
| 含糊请求 | 澄清，未运行 Planner | 5→5 | 保留上一轮规划 |

前五轮规划均保留后端返回的 `is_simulated=false`，正式确认保持禁用。刷新和同一浏览器重新打开均恢复了对话，重新打开时同一会话经服务端校验。真实复验未发生 502/504；页面故障表现沿用浏览器注入结果。单独提供浏览器截图、Playwright 日志、聊天响应及 Planner 跟踪。

## 接口适配

| HTTP | 前端用途 |
|---|---|
| GET /health | 连接检查 |
| GET /curricula | 按当前身份加载培养方案 |
| POST /sessions | 创建会话 |
| GET /sessions/{session_id} | 校验现有会话与当前状态版本。对话、候选恢复来自浏览器缓存，同一浏览器重新打开时需要有效开发身份 |
| POST /chat/turn | 携带会话 ID、培养方案键、X-State-Version。展示回复、状态变更对应的候选、审核逐项结果、证据及记忆候选 |

候选版本使用 D07 的事务语义。成功规划以入参版本加本轮已应用状态变更计算，之后读取会话版本用于比对。待核验、历史、情景预览保持只读；候选有效性、规则结果和模拟字段来自后端。正式确认仍需后端授权与已持久化候选，当前按钮禁用。MemoryGuard 确认与删除、正式确认和服务端历史回滚等待统一接口及联调基线。

## 复现

在仓库根目录安装仓库要求的 Python 依赖。PowerShell 设置隔离开发身份，启动服务：

```powershell
$env:PATHPILOT_DEV_DB = Join-Path $env:TEMP ('pathpilot-d07-' + [guid]::NewGuid() + '.sqlite')
$env:PATHPILOT_IDENTITY_MODE = 'isolated-dev'
$env:PATHPILOT_DEV_TOKEN = '<自设至少 32 字符的本地开发令牌>'
$env:PATHPILOT_AI_MODE = 'mock'
python -m backend.app.business_http --phase2 --db $env:PATHPILOT_DEV_DB
python -m uvicorn backend.app.business_http:app --host 127.0.0.1 --port 5187
```

另开 PowerShell，在 `frontend` 执行：

```powershell
npm ci
npm test
npm run typecheck
npm run build
$env:PATHPILOT_REAL_API = '1'
$env:PATHPILOT_DEV_TOKEN = '<与后端一致的本地开发令牌>'
$env:PATHPILOT_AI_MODE = 'mock'
$env:PATHPILOT_PROXY_TARGET = 'http://127.0.0.1:5187'
npm run test:e2e
```

真实 Qwen 浏览器复跑时，给后端配置 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY`，两个终端均设 `PATHPILOT_AI_MODE=qwen`。用新的隔离数据库启动服务，执行 `npm run test:e2e:real`。用例断言真实 Qwen 来源、状态变更、澄清及恢复。需要独立采集 Planner 输入时，可从根目录运行 `python -m scripts.verify_d07_qwen_http`，先设置 `D07_OUTPUT` 到独立输出文件，避免覆盖团队存档。截图位于 `frontend/test-results/`。
