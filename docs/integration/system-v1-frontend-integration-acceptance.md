# System-V1 D08 前后端联调验收

验收日期为 2026-12-09。工作分支为 `codex/system-v1-d08`，基于本地远程跟踪引用 `origin/integration/system-v1`。GitHub 多次返回连接重置或空响应，表内远程 SHA 是本机最后可核对的跟踪值。

## 成员成果与实际集成

| 成果 | 分支或标签 | 完整 SHA | 处理 |
| --- | --- | --- | --- |
| 历史统一基线 | D06/D07 workflow | `0b9321f1bcb5dc2aea081db73c0efba1cb2fad80` | 属于本轮基线历史 |
| 最新可见统一基线 | origin/integration/system-v1 | `833da5b40ed195f715e621c0e64d13a5319dd41b` | 本轮起点 |
| RC4 候选 | contracts-v3.0-rc4 | `d0a0d4f4df621ac7dc316fc961d460660d08c86b` | 候选，前端类型由该 schema 生成 |
| 组员 1 集成修复 | origin/feature/member1-d05-ai | `9939e816ea228c21d0701bacf3f9e01dc3c33069` | 已在基线 |
| 组员 1 D07 硬学分分支 | origin/feature/member1-d07-credit-bounds | `3970d8dee615f4a21ed5469644992f568626cc82` | 独立路径，与统一路线重叠，未合入。另行报告的独立 ID 防伪提交 SHA 待组员 1 提供或远程恢复后核对 |
| 组员 2 Phase 1 | origin/fix/course-prereq-p0 | `11872a91943541a1bf6fa5642ea7d5b6d17412d9` | 已在基线 |
| 组员 2 Phase 2 | origin/feature/phase2-target-colleges | `a4f0a734e660198116d58bdbd472b65982112261` | 已在基线 |
| 组员 3 D06 | origin/codex/member3-d06-business-closure | `2afb803ddf7160a821b54faba30e72c8887ed57b` | 已在基线 |
| 组员 3 D07 | origin/codex/member3-d07-real-qwen-e2e | `f8c391b720477157cabf01c314800907a068fb70` | 已在基线 |
| 组员 3 正式动作 | origin/codex/member3-business-execution | `396f1fca8a13ea998147cf3d2755967b80e16641` | 已在基线 |
| 组员 3 MemoryGuard | origin/codex/member3-memoryguard-formal-context | `833da5b40ed195f715e621c0e64d13a5319dd41b` | 已在基线 |
| 组员 4 Planner | origin/feature/member4-planning | `a2941ec01beecf6e5c37e4560dae497e9e6c374f` | 合并 `f290973fbbaeddff6150eb7863001a3738507aa1`。评分冲突采用组员 4 的已核对版本，包含缺证据中性分及模拟标记 |
| 组员 4 联调证据 | origin/review/member4-acceptance | `440c235023500022b92faf83e4b6ec6f2729d813` | 合并 `b73e4a393073c5d7fa4ddc7c6bf0fe8835e56bbe` |
| 组员 5 可见前端 | origin/feature/member5-frontend | `745207434b88cf819ca35efb617a1748d63f62da` | 已在基线。最新本地补丁的 SHA 和远程分支未核实，组员 5 报告的 9 项单测未纳入本轮统计 |

组员 2 相关数据历史还包括原件 `c6e918b13664cbc208829839ad5c03077c6a7aeb`、方向字典 `968ec86a8adbab2ea6858503414ac9f88e7`、专业代码修复 `b1fa4f0349f089d23f9ebcb9143ae72d475dded5` 和先修样本 `5e9879019f3f749825f600b5f15ba015c3855ad8`。

## 实际接口和状态

- `GET /curricula` 返回完整五字段 `CurriculumKey`。本次配置为 2025 级数据科学与大数据技术，`080910T`、`none`、`uibe-2025-080910T-none`、版本 `1`。
- `POST /sessions` 返回 `session_id` 与 `state_version`。 `GET /sessions/{session_id}` 返回同一身份和方案下的版本、会话轮次、上一次审核或规划及可见记忆。迁移 008 保存看板。写入与轮次、候选和状态变更处于同一事务，刷新时重新读取 SQLite 状态。
- `POST /chat/turn` 发送完整培养方案键和 `X-State-Version`。审核和规划由 RC4 的 `CreditAuditResult` 和结构化规划载荷承载。旧结果照常可看，页面标明结果轮次及版本。澄清只记录会话轮次，失败和失效结果不会成为正式确认入口。
- D07 学分解析继续复用原有 `goal.credit_range` 和 `credit_limits.py`。现有内部持久化键仍为 `constraints.credit_bounds`，仅对应这一条既有执行路径。本轮未移植组员 1 的同名独立输入实现。
- MemoryGuard 的 pending、confirmed 和删除状态来自服务端。前端按 `memory_id` 发起预授权，经用户再次点击后提交现有授权令牌。SQLite 中记忆与合成修读记录隔离。正式规划确认、培养方案正式切换和回滚仍不可用。已有模拟及 UNKNOWN 拒绝门禁由后端回归覆盖。
- 业务拒绝和版本冲突按后端状态码及业务码展示。浏览器验证无凭据 401、未知会话及越权访问另一名合成学生会话均为 403，受控 503 后继续使用 API 模式。回归覆盖 409、过期响应和候选门禁。

## 真实 Qwen 浏览器

Edge 与实际 Vite、Uvicorn、qwen-plus 及独立文件型 SQLite 联调。所有学生数据为合成测试数据。Phase 2 使用正式培养方案来源，覆盖状态为 PARTIAL。审核没有把合成修读证据当作已核验修读。规划审计结果明确表达缺口，搜索截断按实际响应标记。

| 场景 | 观测 | 结果 |
| --- | --- | --- |
| A | 页面选方案，真实创建会话，审核 HTTP 200，覆盖 PARTIAL | 通过 |
| B | Planner 软目标 18→15，候选 18/18→15/15，版本 0→1→2 | 通过 |
| C | Planner 硬范围 6–8→3–3→撤销，候选 8/8→3/3→15/15，版本 2→3→4→5 | 通过 |
| D | 澄清 HTTP 200，状态版本 5，页面保留第 6 轮结果并标为历史 | 通过 |
| E | 注入 HTTP 503，展示错误并保留版本 5 的历史结果，后续请求仍走真实服务 | 通过 |
| F | 刷新读取原会话，恢复第 4 轮、状态版本 7 的看板。另一个合成学生已创建真实会话，使用当前学生的浏览器读取该会话返回 403 | 通过 |
| G | 正式目录、合成修读和审计缺口分开。真实 Qwen 模拟减少 3 学分，页面标记只读，SQLite 正式看板仍为第 3 轮、版本 2 | 通过 |
| H | 桌面审核与澄清，390px 移动视口滚动宽度不超过视口 | 通过 |

补测模拟首轮返回 502，真实模型输出含冗余顶层 `scope=simulation`。解析器仅在已标记只读的模拟操作上归一化该等价字段，复验 HTTP 200、`is_simulated=true`、`scenario_diff.credit_delta=-3.0`。失败及复验均保留证据。

真实记忆 `03e6eb08-3647-5a94-887e-2980160434de` 在浏览器和 HTTP 中先为 pending，授权后为 confirmed，版本 5→6。新会话以该记忆作为 Planner 课程组偏好。授权删除后版本 6→7，SQLite 中为 deleted，后续 Planner 输入为空偏好列表。浏览器实际通过两次授权按钮完成状态转换。

## 回归与证据

| 检查 | 结果 |
| --- | --- |
| 后端全量 pytest | 496 通过 |
| Planner 评测 | 14/14 |
| 前端单元测试 | 6/6 |
| TypeScript | 通过 |
| Vite 生产构建 | 通过 |
| Playwright 本机演示及拦截 | 6/6，其中一项为过期响应回归 |
| 真实后端配 Mock 模型 | 独立 Edge 浏览器采集，审核、18→12、硬范围、澄清、503 与刷新。模型来源标为 Mock 或 system |
| 真实 Qwen | 独立 Edge 浏览器采集，上表逐项记录。正式业务未完成场景不计入通过数 |

证据目录为 [artifacts/system-v1/d08](../../artifacts/system-v1/d08)。各模式的 `browser.json` 含页面文本及脱敏 HTTP，`openapi.json` 来自实际 Uvicorn，`trace.jsonl` 含 Planner 输入及模型追踪，`sqlite.json` 含持久状态及结构化候选，PNG 为桌面和移动端实拍。503 为浏览器定向注入。版本变化由浏览器的会话读取、Planner 输入、候选和 SQLite 记录交叉核对。

复验入口为 `python -m scripts.verify_d08_browser`。按现有环境配置 Qwen，或设置 `D08_QWEN_ENV` 指向已有本地配置，前端使用锁定依赖及已安装的 Edge。设置 `D08_MODE=mock` 单独测实际后端加 Mock 模型，设置 `D08_SCENARIO_ONLY=1` 补测情景和学生隔离。浏览器程序与前端使用同一个 HTTP 入口。

## 剩余阻断

- 组员 5 负责提供最新前端补丁完整 SHA。组员 1 负责提供独立 ID 防伪提交的完整 SHA。当前可见 SHA 如上。
- 组员 2 和组员 3 负责扩展目录覆盖与可信修读数据。当前正式目录覆盖仍为 PARTIAL。
- 组员 3 和组员 4 负责正式规划确认、切换和回滚的可执行后端与联验。当前后端门禁有效，业务能力未开放。
- 集成维护人负责复核 GitHub 分支头和发布状态。待发布的代码提交是 `57b67b0b4fb19dc35d86bec104c7eb4b30fbed18`，验收证据补充在其后。GitHub 连接故障时，本轮代码和证据保留在独立工作分支。
