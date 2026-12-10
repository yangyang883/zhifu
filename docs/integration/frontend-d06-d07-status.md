# 前端 D06-D07 真实联调改造记录

- 基线：`0b9321f1bcb5dc2aea081db73c0efba1cb2fad80`
- 范围：仅修改前端接入层、工作台视图、样式、前端说明和 E2E 用例；不修改后端业务逻辑。
- 依据：`docs/integration/d06-d07-workflow-acceptance.md`、`docs/integration/system-v1-api-handoff.md`、`docs/integration/phase2-target-colleges-acceptance.md`。

## 本次代码改造

1. 真实 API 模式默认启用；只有用户显式选择「演示模式」才加载本地 Mock。
2. 增加真实后端连接设置：开发 Bearer Token 只存当前标签页 `sessionStorage`，提供健康检查和目录重载。
3. API 客户端覆盖 `/health`、`/curricula`、`/sessions`、`/sessions/{id}`、`/chat/turn`；校验目录、会话和聊天响应结构。
4. HTTP 401/403/409/422/503、超时、网络错误分别给出安全提示；不将错误转成 Mock 成功响应。
5. 工作台保留同一服务端会话，并在每轮请求前读取当前 `state_version`。
6. 增加第二轮「改为12学分并重新求解」入口，对应当前 `business_http.py` 登记的 `改为12学分` Mock Parser 场景。
7. CreditAudit 显示覆盖状态、PASS/FAIL/UNKNOWN 计数、规则明细、证据引用、数据缺口及 `simulated` 标识；没有数值汇总时不推算学分百分比。
8. Planner 显示规划状态、候选、告警、模拟标识；保留 UNKNOWN、候选不足、数据缺口。
9. 正式确认、服务端回滚和记忆生命周期操作显示为未接入/禁用态；本机快照明确不是服务端历史。
10. 原有演示 E2E 场景改为显式选择 Mock，避免默认真实模式失败后误用演示结果。

## 已知后端边界（以当前基线文档和代码为准）

- 当前 `business_http.py` 使用隔离开发身份，`/curricula` 返回当前身份可见目录，不等于所有 14 套 Phase 2 入库方案都可由该身份同时选择。
- 当前工作流默认 `PATHPILOT_AI_MODE=mock`；`source=mock` 必须如实显示，不得称为 Qwen 实际推理。
- 当前审核和规划响应可能带 `simulated=true` / `is_simulated=true`；前端显示标识，不宣称个人修读事实或真实教学班时间已核验。
- 正式确认、回滚和完整记忆生命周期仍待后端接口验收。

## 本包验证状态

- 已进行：源码、验收文档、API handoff 文档和既有 HTTP JSON 记录检查；前端改动已写入源码包。
- 未进行：本次修改后的 `npm run typecheck`、`npm test`、`npm run build`、Playwright 实测、真实 Uvicorn 重启及桌面/移动浏览器截图。
- 因此本文件不声称本次前端联调已通过；请在具备 Node.js、Python 依赖和浏览器的本地环境按 `frontend/README.md` 执行验收。
