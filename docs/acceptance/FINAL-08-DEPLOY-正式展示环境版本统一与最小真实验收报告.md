# FINAL-08-DEPLOY 正式展示环境版本统一及最小真实验收报告

- 目标分支：`feature/catalog-base-restore`
- 目标产品 SHA：`822e25e6535938ccded4be2908569f630d05d56d`
- 执行时间：2026-12-18（GMT+8）
- 对外分享地址：`https://a3b1c9ed9abe7d052.app.workbuddy.host/?sharecode=6GG6BTBUXS`
- 验收方式：全部 4 轮经**对外分享域名**发起（真实 qwen-plus + native 协议，非 Mock、非仅本地 API）

---

## 1. 旧部署实际版本及具体原因

**结论：运行环境实际代码就是目标版本 `822e25e`，并非旧代码；唯一不一致是“构建标识”被旧环境变量覆盖。**

核查证据（部署前，PID 3280）：

| 核查项 | 实测结果 | 判定 |
|---|---|---|
| 对外服务进程 | PID 3280，`uvicorn publish_server:app --host 0.0.0.0 --port 3100`，cwd `/workspace/zhifu-catalog-base` | 端口是 3100，非 3000 |
| 工作树 Git SHA | `822e25e6535938ccded4be2908569f630d05d56d`（目标版本） | 代码已是最新 |
| backend 加载路径 | `/workspace/zhifu-catalog-base/backend/app/native_runtime.py`（工作树源码） | 非旧代码 |
| pyc 缓存 | 无新于进程启动时刻的 .pyc | 无旧字节码 |
| 前端 dist | 构建于 12-17 20:06，源码最新 12-17 00:20，产物哈希与重建结果一致 | 前端已是最新 |
| 进程环境变量 | `PATHPILOT_BUILD=abc0b074a78c453da549bbbaaa58a4418a4f12f5` | **旧标识来源** |
| 数据库 | `/tmp/a14a15_public.sqlite`（15 套方案、1034 条课程记录，当天仍在写） | 合法展示数据 |

**根因**：`native_runtime.py::_detect_build()` 的优先级是“显式 `PATHPILOT_BUILD` 环境变量 > git HEAD 自动检测”。部署时的自启动命令内联注入了旧值 `PATHPILOT_BUILD=abc0b07…`（合法 40 位 hex），被 `_detect_build()` 直接采纳，因此 `trace.build` 一直上报旧 SHA，造成“后端 build 与产品提交不一致”的假象。产品代码本身始终是最新的 `822e25e`。

因此问题性质是**构建标识陈旧**，不是旧代码运行。修复方向是移除旧标识注入、让 build 从真实 git HEAD 派生，而非把环境变量改成新 SHA 伪装。

## 2. 新部署的实际完整 SHA

`822e25e6535938ccded4be2908569f630d05d56d`（与目标一致，未产生新提交，产品代码零改动）。

## 3. 当前可访问分享网址

`https://a3b1c9ed9abe7d052.app.workbuddy.host/?sharecode=6GG6BTBUXS`

需完整复制含 `?sharecode=6GG6BTBUXS`；首页、后端 health、前端 JS/CSS、4 轮 chat 均经该公网地址验证 HTTP 200。原分享地址保持不变。

## 4. 前后端一致性证据

| 证据维度 | 旧部署 | 新部署 |
|---|---|---|
| 工作树 Git SHA | 822e25e | 822e25e（未变） |
| 后端实际加载模块 | 工作树 native_runtime.py | 工作树 native_runtime.py |
| backend `BUILD`（无覆盖时自动检测） | 822e25e | 822e25e |
| 进程 PATHPILOT_BUILD | `abc0b074…`（旧，覆盖） | **未设置**（走 git 自动检测） |
| 4 轮真实请求 `trace.build` | abc0b074… | **822e25e（4/4 轮）** |
| 服务进程/cwd | PID 3280 / 工作树 | PID 7315 / 工作树 |
| 前端产物哈希 | index-BL44tPZo.js / index-BfutgYdU.css | 重建后哈希完全一致 |
| 分享链接返回资源哈希 | 与本地一致 | 与本地一致 |
| 数据加载 | 15 套方案 / 1034 条课程 / 18 官方来源 | 同左，正常 |

> 说明：当前 `git status` 因新增未跟踪的部署验收脚本与 `publish_server.py` 而显示 dirty，若现在冷启动，`_detect_build()` 会据实上报 `822e25e-dirty`。运行中进程在这些文件创建前启动，故 4 轮 trace 为纯 `822e25e`。这是未提交证据文件所致，非产品代码改动。

## 5. 四轮真实问答结果

全新合成学生会话（workspace `73bc9c89cd30bc7a`，2025 级数据科学与大数据技术，无预设记忆），单一 session 连续 4 轮，真实 qwen-plus + native，共 20111 Token / 6 次模型调用。逐轮明细见 `tests/acceptance/final08_deploy/final08_deploy_result.json` 与 `final08_deploy_log.txt`。

| 轮次 | 用户问题 | 任务路由 / 工具回执 | build | Token/调用 | 响应 | 满足度 |
|---|---|---|---|---|---|---|
| T1 | 数据库系统开发，Python 尚可、概率统计吃力，选 3 门专业课（排除通识通修）并说理由 | `recommend_courses` / selection / new；工具 `recommend_courses: ok` | 822e25e | 1843 / 2 | 10.4s | **部分满足**：给出 3 门及理由，但其中 2 门（AIF111、AIF112）被标为“通识课程”，与“不要通识和通修”冲突 |
| T2 | 培养方案里有没有《数据库系统与前沿技术》，有则报学分/类别/先修/出处并解释为何未进前三 | `recommend_courses` / explain；工具 `recommend_courses: ok`、`course_details: ok` | 822e25e | 0 / 0（复用上轮结果与卡片） | 0.5s | **部分满足**：未正面回答“有没有”，把课程名落到 CMP252《数据库系统》，先修/出处与“为何未进前三”解释不完整 |
| T3 | 只查 BDT214 的中文课名、类别、学分、官方页码 | `search_rules` / catalog；工具 `search_rules: ok`、`course_details: ok`；`delivered=false` | 822e25e | 18268 / 4 | 9.8s | **未满足**：误走培养规则工具，返回学分规则摘录，未给出 BDT214 的课名/类别/学分/页码 |
| T4 | 只比较“数据库系统开发 vs 算法研究”两个职业方向，不要推荐课程 | `recommend_courses` / compare；工具 `recommend_courses: ok` | 822e25e | 0 / 0 | 0.4s | **未满足**：明确要求不推荐课程，仍复用课程比较模板并列出 3 门课 |

**重点核查项结论**：

1. **明确职业方向比较时，是否仍复用课程比较模板** → 是。T4 用户明确“只想比较两个职业方向、暂时不要推荐课程”，系统仍走 `recommend_courses`/compare 并输出 3 门课程卡片。
2. **明确查询单门课程时，是否仍调用无关的培养规则工具** → 是。T3 用户“只查 BDT214 基本信息”，系统走 `search_rules`，`course_details` 未取回该课，返回学分规则摘录，`delivered=false`。
3. **复合追问能否同时完成课程事实查询与推荐原因解释** → 部分。T2 同时触发 `course_details` 与推荐解释，但课程名错配（用户问《数据库系统与前沿技术》，回答落到 CMP252《数据库系统》），且未正面回答“是否在培养方案内”。

数据背景：BDT214《数据库系统与前沿技术》属 **2024 级信息学院培养方案**（第 10 页，4 学分，专业课程），本次 workspace 为 **2025 级数据科学方案**，该课程不在当前绑定方案内——这是 T2/T3 结果的数据前提。

## 6. 仍然存在的业务问题（本轮只记录，未修复）

按修改边界，以下均属推荐评分 / Agent 决策 / 事实证据类业务缺陷，本轮不改：

1. **职业方向比较误用课程推荐模板**（T4）：明确“不要推荐课程”的方向比较仍进入 `recommend_courses` 并产出课程卡片。
2. **单课查询误调培养规则工具**（T3）：明确单门课程事实查询走 `search_rules` 而非课程详情精确定位，导致 BDT214 基本信息未返回。
3. **课程名错配与复合问题不完整**（T2）：《数据库系统与前沿技术》被落到 CMP252《数据库系统》，“是否在方案内/为何未进前三”未正面回答。
4. **推荐结果含被排除的通识课**（T1）：用户要求排除通识通修，结果中 AIF111/AIF112 被标为通识课程。
5. **build 标识在冷启动时可能显示 `-dirty`**：因未跟踪的验收脚本与 `publish_server.py` 存在，非产品代码问题。

## 7. 部署相关实际修改及回滚方式

**实际修改（均为部署配置/启动入口/构建/版本识别，未动业务代码）**：

1. 重新构建 Vue 生产前端：`cd frontend && npm run build`（产物哈希不变，前后端同源）。
2. 停止旧服务 PID 3280，从旧进程导出合法环境（去掉 `PATHPILOT_BUILD` 与 `TRIGGER_REBUILD`），用干净环境重启 `publish_server:app` 于 3100（新 PID 7315），build 走 git 自动检测得 `822e25e`。
3. 通过 `replaceCloudStudioConfig` 重写自启动配置为干净命令：source `.env` + `unset PATHPILOT_BUILD` + 显式导出合法 PATHPILOT/QWEN 变量 + uvicorn 3100；端口仍 3100，分享网址不变，未来重启也不再注入旧 build。
4. 新增验收证据：`tests/acceptance/final08_deploy/`（运行脚本、结果 JSON、日志）。

**备份**（修改前）：

- 目录：`/workspace/.deploy-backup-20261218-150108/`
- 内容：`a14a15_public.sqlite`（完整性 `ok`，15 套方案）、`env.bak`、`state.json.bak`
- 未删除任何学生数据，未做破坏性 DB 重建，未改 main / D10 / RC4。

**回滚方式**：

1. 服务回滚：用备份环境重启即可恢复旧 build 标识（不影响业务代码）：
   `PATHPILOT_BUILD=abc0b074a78c453da549bbbaaa58a4418a4f12f5 <合法环境> python3 -m uvicorn publish_server:app --host 0.0.0.0 --port 3100`
2. 自启动配置回滚：重新提交含旧 `PATHPILOT_BUILD` 的 start-cmd 到 `replaceCloudStudioConfig`。
3. 数据库回滚：从备份目录复制 `a14a15_public.sqlite` 覆盖 `/tmp/a14a15_public.sqlite`（仅在确认需要时）。
4. 前端回滚：本案前端产物无变化，无需回滚。
5. 产品代码：本轮未改动，无需回滚；始终为 `822e25e`。
