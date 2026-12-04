# 组员3 D01 验收记录

D01 的目标是建立 V3 契约和可验证的最小 Mock 服务。代码验收通过。整体状态为 BLOCKED，原 AlgoVerse 源码审查及其他组员真实确认仍缺证据。

## 仓库及资产

初始提交为 `cf6e320`，初始分支为 `main`。上一轮组员1新增内容和无独有提交的临时分支已清理。工作分支为 `feature/member3-d01-contracts`。检查了 `git status`、`git branch --show-current`、`git branch -a`、`git log -5 --oneline`、README、V3 初始规范、依赖、迁移占位说明、Vue 调用和组员3规划手册。

| 分类 | 结果 |
| --- | --- |
| 可直接复用 | FastAPI/Uvicorn 启动方式、`/curricula` 演示数据、已有 Pydantic 培养方案键、RuleIssue 业务字段 |
| 修改后复用 | `/health`、`/chat/turn`、原有 V3 请求与响应模型、现有 SQLite 迁移目录 |
| 新建 | 领域模型、最小 Resolver、统一校验错误封套、pytest 测试、SQLite 迁移基线、契约和运行证据 |
| 不再使用 | 原路由内联的布尔匹配，对多义与无结果的处理改由 Resolver 提供明确结果 |
| 无法核查 | 当前仓库及已知本地项目文件中未定位到原 AlgoVerse 源码。其 `/parse`、`/run`、Session、Repository、Agent 编排、异常及测试体系均为 BLOCKED |

现有前端使用 Vue/JavaScript。自动化验证覆盖当前页面消费的字段，TypeScript 绑定由前端对接处理。D01 模拟课业请求只返回演示消息及状态，覆盖仍为 PENDING。

## 文件范围和证据

- `backend/app/contracts/v3.py` 定义七个核心模型、ChatContext、选择条件与错误封套。
- `backend/app/curriculum_resolver.py` 按所有已提供条件匹配，区分缺失、多义、无候选和冲突。
- `backend/app/main.py` 复用 FastAPI 入口，生成请求 ID 并在校验失败时返回统一响应。
- `db/migrations/001_d01_baseline.sql` 和 `db/migrations/README.md` 提供可重复执行的迁移基线和 D02 表归属设计。
- `requirements-dev.txt` 和 `tests/test_d01.py` 提供测试依赖、模拟数据和回归断言。
- `docs/contracts-v3.md` 提供公共字段、接口和交接说明。本文件记录验收。
- `artifacts/d01/` 保存领域 Schema、实际服务 OpenAPI、三组 HTTP 请求和响应、健康响应、运行日志及测试输出。

运行了 `python -m pip install -r requirements-dev.txt`、`python -m pytest -q` 和 `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765`。pytest 为 22 通过、0 失败、0 跳过。Uvicorn 启动后通过本机 HTTP 请求验证，见 [HTTP 记录](../../artifacts/d01/http-results.txt)、[服务日志](../../artifacts/d01/uvicorn.log) 和 [pytest 输出](../../artifacts/d01/test-results.txt)。仓库没有 Ruff 配置。

## 图片验收清单

| 编号 | 验收项目 | 结果 | 证据 |
| --- | --- | --- | --- |
| 01 | 建立组员3独立开发分支 | PASS | `feature/member3-d01-contracts` |
| 02 | 完成原有技术资产审查 | BLOCKED | 当前仓库已审查，原 AlgoVerse 源码未定位 |
| 03 | 完成七个核心数据契约 | PASS | V3 Pydantic 模型及领域 JSON Schema |
| 04 | FastAPI 服务实际启动 | PASS | Uvicorn 日志 |
| 05 | /health 返回 HTTP 200 | PASS | HTTP 记录与健康响应 |
| 06 | Mock /chat/turn Schema 校验通过 | PASS | 实际 HTTP 响应通过 ChatTurnResponse 校验 |
| 07 | 2024级与2025级培养方案正确区分 | PASS | pytest 同专业跨年级模拟用例 |
| 08 | 不同专业、方向、版本正确区分 | PASS | pytest 合成五键用例 |
| 09 | 多义培养方案返回澄清 | PASS | 实际 HTTP 200，CURRICULUM_AMBIGUOUS |
| 10 | 完成 SQLite 迁移骨架 | PASS | 内存 SQLite 重跑迁移用例 |
| 11 | 生成公共契约文档及 JSON 示例 | PASS | 契约文档、Schema 与三组 HTTP 示例 |
| 12 | 完成自动化测试并保留证据 | PASS | 22 passed 与实际运行产物 |
| 13 | 获得其他组员真实契约确认 | BLOCKED | 组员1、2、4、5 均 PENDING |
| 14 | 完成本地 Git 提交并取得 SHA | 由提交后核验 | 用 `git rev-parse HEAD` 查验包含本记录的提交 |

## D02 前置条件

组员3与组员1确认意图、上下文和错误字段，与组员2确认完整键、无方向用值、覆盖状态和正式数据来源，与组员4确认方案、约束及 UNKNOWN 产物，与组员5确认请求、响应及错误展示。原 AlgoVerse 的定位依赖项目维护者。SQLite 业务迁移依赖会话归属、版本并发契约及正式培养方案数据接口。
