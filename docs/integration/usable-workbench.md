# 智辅本机工作台验收 · 2026-12-13

本机双击仓库中的 Open-PathPilot.cmd，打开 http://127.0.0.1:4182/ 。依赖已安装的前端包、虚拟环境和本机 Qwen 配置。可用 .venv/qwen-env-path.txt 指向已有的环境配置文件，路径和密钥均不入库。服务绑定回环地址，使用 isolated-dev 身份。同一工作区可能被本机其他使用者访问，不能直接公开部署或当作学校登录。

## 已验证

- 首次勾选已通过课程后可在学业档案更正。成绩可选，限 0–100 分，不能给在修课程录入成绩。记录仅供自查，成绩不自动决定通过状态。工作台从后端更新已通过、在修学分及待处理事项。
- 学习摘要根据档案生成草稿，由用户选用、编辑、保存。对话长期偏好另经授权。推荐结合目标、当前兴趣、负担、修读情况及适用偏好，相关自报成绩只供参考。
- Vue 通过 Accept 选择 NDJSON 进度，默认 JSON 保持原契约。运行阶段即时发送，正文通过核验并提交事务后分段发送。确认以最终结构化结果为准。流开启后的业务错误由 failure 事件表达，HTTP 200 本身不代表成功。
- 在本机 4182 用 Edge 只读检查进度与自报成绩入口。模型验收用另起的 5197 Vue、8057 Uvicorn、文件型 SQLite 和合成学生，未用实际用户档案做模型测试。
- 四项独立真实 Qwen 浏览器用例通过。live-intake 验证入场录课、追问、授权和新浏览器会话读取偏好。live-study-note 验证摘要保存、诊断与回忆。live-recommend 验证 AIT202 自报未通过 52 分、重修提醒、目标和有来源的推荐。live-pathway 验证把建议加入路线及恢复进度。各项分阶段执行，截图来自对应阶段。推荐轮有内容被复核拦截，不据此宣称全部建议完整准确。
- Python 747 通过，Planner 14 通过，Vue 类型检查和构建成功，Vitest 10 通过。另有 10 个工作台浏览器回归（含演示和拦截请求）及 2 个独立异常配置用例通过，均与真实模型用例分开计数。

[工具轨迹](../../artifacts/usable-workbench/native-trace.txt) · [录课](../../artifacts/usable-workbench/catalog.png) · [摘要](../../artifacts/usable-workbench/summary.png) · [上下文](../../artifacts/usable-workbench/recall.png) · [推荐](../../artifacts/usable-workbench/advice.png) · [路线](../../artifacts/usable-workbench/saved-pathway.png)

## 边界

学分自查受现有资料覆盖限制，未知条件仍需核实。无官方成绩同步、正式选课或真实教学班时间。回答核验仅覆盖可识别的事实，无法保证消除所有模型错误。本轮没有重新进行全量独立盲评、生产身份验证或公网部署。
