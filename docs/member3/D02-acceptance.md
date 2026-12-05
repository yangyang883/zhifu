# 组员3 D02 验收

分支 `feature/member3-d02-repository` 从集成基线 `fbb88a6bc5469ba99c55baab89097d2a093c1f20` 创建，工作目录为 `.integration/d02`。检查了现有 worktree、远端引用与提交历史。当前可见组员2数据契约提交为 `b77858b`，未见对方向、正式数据来源、版本和转专业规则的明确 ACK。

| 项目 | 结论 |
| --- | --- |
| A. D02 数据库基础设施 | PASS。可配置连接、逐连接外键、事务和可重试迁移已验证 |
| B. D02 Repository | PASS。六个 Repository 已在明确的合成数据库范围内验证 |
| C. 合成数据持久化 | PASS。空文件、关闭后重开和重复初始化均通过 |
| D. 多学生及培养方案隔离 | PASS。拒绝跨学生读写和错误方案版本，历史版本保留 |
| E. 正式培养方案数据支持 | BLOCKED。组员2正式字典、来源、版本与课程认定规则待确认 |
| F. 原 174 项回归 | PASS。基线与新增测试后的原测试集合均为 174 passed |
| G. D02 整体验收 | CONDITIONAL。数据库基础、Repository 与合成范围验收通过，正式业务迁移保持待确认 |
| H. D03 就绪性 | CONDITIONAL。可用模拟会话与 Repository 开展独立联调；正式数据、生产身份授权、记忆生命周期与写入编排仍待后续 |

## 实际执行与证据

Python 3.13.4 隔离环境，沿用 D01.5 已验证依赖。

| 实际命令或场景 | 结果 |
| --- | --- |
| `python -m pytest -q`（开工前集成基线） | 174 passed |
| `python -m pytest -q --ignore=tests/test_d02_persistence.py` | [174 passed](../../artifacts/d02/baseline-pytest.txt) |
| `python -m pytest -q tests/test_d02_persistence.py` | [8 passed](../../artifacts/d02/persistence-pytest.txt) |
| `python -m pytest -q`（交付前） | [182 passed](../../artifacts/d02/full-pytest.txt) |
| 对同一个空临时文件两次执行 `python -m backend.app.db.seed_demo --path <临时库>` | 首次执行 [1, 2] 并写入，第二次无新增迁移和种子。[输出](../../artifacts/d02/file-demo.txt) |
| `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765`，随后调用 `scripts.d01_review.verify_http`，证据路径设为 artifacts/d02 | [8 个真实 HTTP 场景](../../artifacts/d02/http-results.json)，7 个对话响应通过模型与 Schema 校验。OpenAPI 与领域 Schema 均和基线一致 |
| `npm install --no-package-lock --no-audit --no-fund --ignore-scripts --fetch-retries=0` 和 `npm run build` | [Vite 生产构建通过](../../artifacts/d02/frontend-build.txt) |

专项测试覆盖 DDL 失败和脚本内 COMMIT 失败均不留台账、重开数据库可读原数据、独立数据库相互隔离、外键是否真实执行、方向和五元键、跨方案规则/课程读取、无默认方案、学生跨会话、历史方案版本、课程来源、待确认和已确认记忆、模拟数据禁止核验/确认，以及跨 Repository 写入失败后全部回滚。确认记忆正例为事务内状态探针，最后主动回滚。文件库使用系统临时路径，证据目录只保留输出和 JSON。

## 实现与仍待确认

- 正式实现为通用连接、事务、迁移运行器，以及保持既有 D01 正式迁移序列。
- 实验实现为 opt-in 七张核心表、六个 Repository、受控合成方向字典和合成种子。现有 Contracts V3、HTTP 和前端消费结构保持兼容。
- 组员2负责确认正式方向、来源、版本和旧课程认定规则。组员3负责将确认后的决策落实为正式迁移和服务身份作用域。既有生产 API 不调用本轮 Repository。

[ER 图、关系、Repository 接口及调用示例](D02-database-design.md)
