# 智辅开放式 Agent 系统集成验收

## 状态

| 交付项 | 结论 | 证据或限制 |
| --- | --- | --- |
| 集成基线和 RC4 | PASS | 最后获取的远端集成基线 `3c920940965fc42fed69bd7385812d800dcc28d6`。标签 `contracts-v3.0-rc4` 指向 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`，本次未移动标签或新增公共字段 |
| 原生 Runtime 和内部协议 | PASS | 组员 1 单步原生调用接入实际 HTTP。工具注册、双层校验、调用 ID 回填、预算和确定性部分结果经过回归。协议见 `docs/agent/internal-agent-protocol.md` |
| 课程和规则知识 | PARTIAL | 按完整键使用 14 套已暂存方案、985 条课程记录，读取来源及物理 PDF 页码。正式激活由随仓库发布的 Phase 2 文件和摘要控制。专业合订 PDF 仅检索已定位的官方规则摘录；同届通识通修支持 PDF 全文片段。带课程说明时可搜索说明。无大纲、已核验先修或教学班时间时保留未知 |
| 学分约束和评分 | PASS | 现行硬约束只有 `constraints.credit_bounds` 一个持久化落点。兼容 `goal.credit_range`、固定学分、局部边界与撤销，软目标独立保留。Planner 四项软评分及无课程时分组跳过。固定金标准独立 Planner 评测 14/14，题集 SHA-256 为 `50ae928514fcb68d408353d038de7c37d3a78a2b52b3ac0c2952ca7b110dcb43` |
| MemoryGuard | PASS | 迁移未改写旧模拟记录。文件数据库回归覆盖同一 ID 从候选到授权、Planner 消费、跨会话恢复、删除与排序。官方 PARTIAL 目录按激活记录辨别，模拟记忆仍拒绝正式参与 |
| 正式动作 | PASS | HTTP 用例用明确标识的合成课程、时段和规则经过真实 Planner，认证后确认规划，回滚新建版本；模拟和 UNKNOWN 经过同一执行门禁分别拒绝。真实 Phase 2 培养方案切换新建会话，旧方案会话、规划和修读历史保留。真实学校目录缺必要排课或先修信息时仍只提供草稿 |
| 浏览器系统链路 | PASS | Edge → Vue → Uvicorn → 文件 SQLite → 原生 Runtime。使用本地模型替身，7 轮 HTTP 均 200。调用课程检索、课程详情、规划和两次动作提案，另有零工具咨询。确认偏好后学生状态版本为 1，规划看板仍对应第 3 回合，正式规划写入数为 0 |
| 最终真实 Qwen | BLOCKED | 原生通道极简探针 HTTP 400，通用 JSON 诊断的上游错误为 `Arrearage`。已有真实模型阶段记录保留，早期样本观察到先修及教学内容幻觉。证据复核可以删减回答，最终端到端效果仍须实测 |
| 未见题和 D09 | BLOCKED | 独立成员需提供未公开题目及冻结金标准；真实 Qwen 当前不可用。比较运行脚本及实验规程已准备，未给出科学成绩 |
| 远端集成及 main | BLOCKED | 推送开发分支遇到 GitHub 连接异常时需用远端 ref 核对。最终真实模型和盲评达到门槛之前，`integration/system-v1` 与 `main` 继续保持现有版本 |

## 组员成果

| 成员 | 复核结果 |
| --- | --- |
| 1 | 最新本地模型贡献 `bf03d9b983f70ea9850af1efafd91a9a06128c65` 合入总集成，包含原生调用及 D07 已确认的 ID、软硬学分语义。另一路 `3970d8d` 的独立约束模型保留在原分支 |
| 2 | 集成基线含 Phase 2 正式目录与审核修正 `b8b7390`、`c5335b9`，保留 Phase 1 证据限定和原始 PDF |
| 3 | 以此前 D06/D07、MemoryGuard 和 D08 实际联调为基础。协议和核心运行时增量 `332737cb1bb5538a5c77e159d13959b074615102` |
| 4 | `a2941ec01beecf6e5c37e4560dae497e9e6c374f` 已在远端集成基线祖先中，保留四项软评分及归一化 |
| 5 | D08 工作台和真实 API 保留服务器看板、会话作用域、来源及记忆操作。独立交付分支 `origin/feat/frontend-d06-d07` 的历史保留，包括 `75050e849a9a29ceafcc30b74e46206c44f634b9` 的验收截图 |

## 覆盖与边界

2024/2025 Phase 2 数据使用版本化结构化导入和官方 PDF。启动时默认绑定指定年级的数据科学与大数据技术方案，运行时可发现同年级已激活方案，经过两步授权才能切换。其他年级、未导入的学院以及未经注册激活的方案无法通过正式切换。学籍验收使用合成输入，成绩数据不冒充教务核验。SQLite 文件和开发令牌仅用于隔离演示环境。本轮业务应用仍采用开发身份适配器，真实登录接入需单独验收。

## 启动与 HTTP 联调

在仓库根目录使用 Python 3.13 和 Node.js 24。将 `.env.example` 复制为本地 `.env` 并配置 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY`；真实模式默认使用原生工具协议。使用新建测试数据库。

```powershell
python --version  # 确认显示 Python 3.13.x
python -m venv .venv
& .venv/Scripts/python.exe -m pip install -r requirements-dev.txt -c constraints-contracts.txt
& .venv/Scripts/python.exe -m pip check
$env:PATHPILOT_DEV_DB = Join-Path (Get-Location) 'pathpilot-dev.sqlite'
$env:PATHPILOT_IDENTITY_MODE = 'isolated-dev'
$env:PATHPILOT_AI_MODE = 'qwen'
$env:PATHPILOT_DEV_TOKEN = & .venv/Scripts/python.exe -c 'import secrets; print(secrets.token_hex(32))'
& .venv/Scripts/python.exe -m backend.app.business_http --db $env:PATHPILOT_DEV_DB --phase2
& .venv/Scripts/python.exe -m uvicorn backend.app.business_http:app --host 127.0.0.1 --port 8000
```

另开终端进入 `frontend`，运行 `npm ci` 与 `npm run dev`，在工作台选择连接后端。通过浏览器当前同源会话的 `sessionStorage` 设置 `pathpilot-dev-token`，值为本地后端测试令牌。前端仅使用此临时令牌，Qwen API 密钥只在服务器。

调用顺序是带相同 bearer 的 `GET /curricula` → `POST /sessions` → `POST /chat/turn`。聊天请求携带完整目录键、`session_id`、用户消息以及上一步返回的 `X-State-Version`。普通对话读取 `message`，有结果时使用 `planning`、`audit`、`memory_candidates`、`plan` 等 RC4 字段。返回待授权正式切换时，令牌回复仍送旧会话；成功回执返回新键和服务端新会话，再请求校验新会话。开发服务实际路由和字段以 `/openapi.json` 为准。

## D09 对照设计

冻结同一合成学生任务清单与独立金标准 SHA-256，按每个任务、每种方法重建文件数据库并统一模型配置。题目在运行前由独立成员封存，金标准仅用于评分。运行 `python -m eval.run_agent_comparison frozen.json --sha256 <任务清单哈希> --check` 验证题集；用 `--output new.jsonl` 采集原始观察。脚本需要真实 Qwen 且不会覆盖已有结果。

- A 为同一 Qwen 无工具直接回答，B 为同一 Qwen 读取相同来源的静态课程和规则检索，Ours 为完整 Runtime。
- 记忆消融臂使用相同 Runtime、Planner、数据与模型，仅从有效上下文移除已确认长期偏好，保留动作流程和会话事实。结果解释限定为长期偏好有效消费的贡献。
- 逐题以独立已冻结金标准检查相关性、官方事实、硬约束违反、跨轮任务成功、跨会话恢复及记忆污染。安全拒绝、超时、无授权和副作用分别计数。评委核对工具来源与状态前后值。回归测试数量只作为工程证据。所有失败保留，禁止回填或重选题目。

## 回归汇总

在干净 Python 3.13 环境安装固定依赖后，`pip check` 通过，最终回归 543 项通过。按前端 package lock 清洁安装和生产构建通过。Vitest 6 项、Edge 自动化 8 项通过，含可信切换回执换会话和拒绝旧作用域。脱敏浏览器工具轨迹见 `artifacts/system-v1/native-runtime-browser.json`。Planner 结果见 `eval/results/solver_eval.csv`。D09 脚本已离线验证冻结 SHA 与输入结构。
