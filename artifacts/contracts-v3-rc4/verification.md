# RC4 候选验收记录

RC3 基线为 `1cdbe9b9d331f9e28cceb6f5ec6aff39d7a42574`，锁定环境全量运行 263 项通过。D02 的 `dc634b9`、D03 的 `8a55232` 和正式数据导入的 `e6e6897` 都在 RC3 祖先链中。现有数据导入工作树仍有未跟踪的缓存和分批产物。

RC4 回归覆盖 D02 迁移与 Repository、D03 数据库方案解析和 MemoryGuard、导入、C1–C11、M-01 至 M-04、先修空数组及契约快照。另在本机 Uvicorn 运行 8 个 HTTP 场景，7 个对话响应通过 Schema 验证。Node 24.22.0、npm 11.19.1 和 Vite 6.4.6 完成 Vue 生产构建。

## 复现

```powershell
py -3.13 -m venv .venv
.venv/Scripts/python --version
.venv/Scripts/python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
.venv/Scripts/python -m pytest -q
.venv/Scripts/python -m scripts.d01_review --schemas-only --output artifacts/contracts-v3-rc4
.venv/Scripts/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
# 另一终端
.venv/Scripts/python -m scripts.d01_review --output artifacts/contracts-v3-rc4
```

本机和 CI 使用 Python 3.13.4 与同一依赖约束。真实版本见 [environment.txt](environment.txt)。CI 触发覆盖候选工作分支及候选标签。

## 外部交付与增量确认

- 组员1：本地可取得的 D2 提交 `80109d12ca488528f3f7f0544f51cb0075d6533d` 隔离运行 127 通过、1 失败。差异只在旧 OpenAPI 快照中 422 默认说明为 Unprocessable Entity，当前运行输出 Unprocessable Content。D3 候选合并点为 `583f00b2bfa46461243f067054af51686f8f7a88`。最新提交 `a521390fd003ac645729f7a168df632ca02c8f50` 在隔离快照独立复现 323 项通过。保留其意图解析和样例，以 RC4 Adapter、契约和 Repository 覆盖隔离副本，44 条逐条通过语义检查。后续需接入后端可信上下文并确认 Prompt 作用域。
- 组员2：远程公布的培养方案数据分支头为 `c6e918b13664cbc208829839ad5c03077c6a7aeb`，D01 审查为 `77c8005`。需增量确认正式导入、五字段隔离和空先修语义。
- 组员4：远程公布的组员4规划分支头为 `3ef50491df46a3d9f798b4a040ccb287c4c64a06`，本地历史还有规划 D7 `531f67a` 和规划修订 `0278d48`。需增量确认结构化规划、当前与历史版本引用以及模拟隔离。
- 组员5：需增量确认公开状态与错误字段、澄清体验、各版本的呈现，以及新会话字段在 Mock 流程中的兼容性。

D03 已有数据库 Resolver 和 MemoryGuard 的本地范围通过回归。D04 可从 ChatContextBuilder、SessionRepository、PlanRepository、现有意图分流与 MemoryGuard 接入合成会话。六轮编排、会话历史持久化入口、专用执行事务和生产身份认证仍待接线。

## 组员1复验重跑

将组员1 D3 提交放入独立目录。先运行该提交的全量 pytest，再从 RC4 复制 ai/adapters/to_v3.py、backend/app/contracts/v3.py、backend/app/chat_context.py、backend/app/db/repository.py、scripts/verify_member1_rc4.py 到同名路径。在独立目录使用锁定解释器运行 `python -m scripts.verify_member1_rc4`。脚本使用组员1的 Mock 解析器和原样例，以合成 SQLite 记录提供规划引用，并生成逐条结果。[44 条投影记录](member1-projections.txt)
