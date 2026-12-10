# 智辅 PathPilot · 组员五前端

Vue 3 + TypeScript + Vite。采用方案 A：浅色、邦迪蓝的对话式学业规划工作台，桌面三栏，手机切换对话与结果。

## 启动

需要 Node.js 20.19+（本次使用 24）。在 `frontend` 目录运行：

```sh
npm ci
npm run dev
```

默认本地演示，无需模型或后端。页面右上角可切换连接后端；Vite 将 `/api` 代理到 `http://127.0.0.1:8000`。后端启动方法见仓库根目录说明。生产部署须配置同源 `/api` 反向代理，或通过 `VITE_API_BASE_URL` 指定服务地址；跨域由服务端配置。

可复制 `.env.example` 为 `.env.local`；禁止把密钥放在任何 `VITE_` 变量中。演示模式是固定样例和简单条件筛选，不调用模型。

## 交付内容

- 对话工作台、培养方案选择、候选 A/B 对比、只读情景预览。
- 学分演示、UNKNOWN / PASS / FAIL 分离、规则依据弹窗。
- 本机偏好待确认/保存/删除，课程档案草稿与 CSV 导出，历史方案只读快照。
- 完整培养方案键隔离、过期响应拦截、后端错误反馈、手机布局和弹窗键盘操作。

## 真实接口边界

对接当前仓库的 `GET /curricula`、`POST /sessions`、`GET /sessions/{session_id}` 和 `POST /chat/turn`。请求通过 `X-State-Version` 传递服务端状态版本。

目录按后端实际结果展示，不承诺所有年级/专业均已核验。界面本地样例只有两个虚构培养方案，均标为待核验。真实学分数值、档案提交、服务器记忆确认/删除、正式方案确认/回滚尚无可用独立接口；本机操作不代表正式写入。

浏览器存储仅供工作区恢复和演示，不用于保存教务密码或开发 Token。开发 Token 保留在当前浏览器标签页的 `sessionStorage`。本机工作区可在浏览器站点设置中清除。

顶部使用用户提供的人工智能与数据科学学院院徽，配合学院名称；来源记录见 `public/ASSETS.md`。系统标注为学生课程项目。

## 验证

```sh
npm test
npm run typecheck
npm run build
npm run test:e2e
```

浏览器测试默认使用已安装的 Microsoft Edge，端口 5185。其他系统可将 `playwright.config.ts` 中 `channel` 改为已安装的浏览器配置。截图输出到忽略提交的 `test-results/`。

2026-12-05：6 项单元测试、5 项浏览器测试及生产构建通过；检查了桌面 1440px、超宽屏 2560px 和手机 390px 截图。浏览器后端错误测试采用拦截请求，不代表真实服务端全流程验收。

## D07 组员五联调修复补充

本节适用于基线 `f8c391b720477157cabf01c314800907a068fb70`。

- 澄清响应和应用级错误不会清空上一轮成功结果。
- 最近一次 API 会话 ID、对话消息和成功结果保存在本机工作区；刷新时先恢复显示，再通过真实 `GET /sessions/{session_id}` 重新核验当前状态版本。
- 服务端当前版本无法读取、与候选生成版本不一致时，旧候选只保留查看，不作为当前有效候选。
- 后端标记 `simulated=true`、候选含 UNKNOWN/FAIL 或 `valid=false` 时，不允许将其视为可用的正式候选。
- 不实现正式方案确认、历史回滚、MemoryGuard 确认/删除；不改写后端 `simulated` 值。
- 后端错误不会自动回退 Mock。

### 本机恢复范围

当前后端 `GET /sessions/{session_id}` 只返回会话 ID 和状态版本，没有提供会话历史读取接口。因此刷新后的消息记录来自本机缓存，不是重新从服务端下载的历史。当前版本及会话可访问性必须以服务端响应为准。

### 可选真实 Qwen 浏览器测试

先按 `docs/integration/system-v1-api-handoff.md` 初始化 Phase 2 数据库并启动 Uvicorn，设置 `PATHPILOT_AI_MODE=qwen` 和真实 Qwen 配置。另开 PowerShell，设置与后端相同的本地开发 Token：

```powershell
$env:PATHPILOT_REAL_API = '1'
$env:PATHPILOT_AI_MODE = 'qwen'
$env:PATHPILOT_DEV_TOKEN = '与后端相同的本地开发Token'
npm run test:e2e:real
```

真实 Qwen 用例核对 HTTP 来源、软目标 18→15、硬区间 6–8→固定 3→撤销、澄清、状态版本及本机恢复。复现命令和验收范围见 [D07 前端联调验收](../docs/integration/frontend-d07-acceptance.md)。
