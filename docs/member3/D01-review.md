# 组员3 D01 二次审查

| 评级 | 结果 | 依据 |
| --- | --- | --- |
| D01 核心工程验收 | PASS | 原 22 项测试保持通过，全量 55 项通过，真实 HTTP 和 Schema 校验通过 |
| 公共契约正式冻结 | BLOCKED | 组员1、2、4、5 尚无真实 ACK |
| D02 开发就绪性 | CONDITIONAL | 可做不依赖身份和主键决策的设计、测试准备。正式业务迁移须等方案唯一约束、方向字典、学生与会话归属获确认 |

## Git 基线与组员1清理核查

开始时位于 `feature/member3-d01-contracts`，工作区干净，HEAD 为 `83f6258f4f54942d726bd8054fbaef58472c7eb0`。已执行 `git status`、`git branch --show-current`、`git log -5 --oneline`、`git show --stat 83f6258`、`git reflog --all`、`git branch -av`、`git remote -v`、`git fsck --no-reflogs --unreachable` 及相关 `git ls-tree`。

reflog 中从 `main` 切入组员1临时分支、再切入组员3分支时均为 `cf6e320`。现有引用与 fsck 未显示组员1独有提交或不可达提交。不可达树 `3f916819d4aba64d83b4da60e74d34f8aca1f70a` 仍含组员1 AI 草稿及样例路径，证明部分删除内容当前仍有 Git 对象。未提交工作无法用提交历史证明完整性，而且不可达对象可能被 Git 清理。本轮仅检查对象和路径，没有恢复、删除或覆盖组员1文件。

## 实际阅读和核对

核对了 `backend/app/contracts/v3.py`、`backend/app/curriculum_resolver.py`、`backend/app/main.py`、`db/migrations/001_d01_baseline.sql`、`tests/test_d01.py`、`docs/contracts-v3.md`、`docs/member3/D01-acceptance.md`、`artifacts/d01/` 的样例、Schema 与日志，以及 Vue `Workbench.vue` 和 Vite 代理。原 22 项测试覆盖完整键正例、方向冲突、缺失、多义、无匹配、输入错误及迁移幂等。其样例不足以验证只改一个身份字段且存在替代候选的冲突，也未覆盖嵌套响应归属和布尔版本号。

## 缺陷与修复

| 严重度 | 核查结果 | 修复位置或未决原因 |
| --- | --- | --- |
| P0 | 本轮未发现 D01 运行路径上的 P0 | 审查范围为 Mock 服务与本轮契约 |
| P1 | 唯一有方向候选可替代学生的方向选择 | `curriculum_resolver.py::resolve_curriculum` 对按专业筛选或显式 null 的未选方向单列 PROGRAM_TRACK_REQUIRED，完整键保持原比较逻辑 |
| P1 | ChatContext 和响应中的嵌套档案、计划、记忆候选可与外层学生或方案冲突 | `v3.py::ChatContext.match_profile_scope`、`ChatTurnResponse.validate_status` 检查完整归属与候选状态。客户端提交 student_id 继续返回 422 |
| P1 | 状态修改可指向身份字段，版本号可被强制转换，CLARIFY 可带版本 | `v3.py::StateDelta` 限定目标路径、值与严格版本类型。具体允许修改的字段和版本冲突由后续执行器处理 |
| P1 | Mock 或模拟记忆可被确认为正式记忆，模拟意图可通过响应携带正式计划 | `v3.py::Memory.scope_facts`、`ChatTurnResponse.validate_status` 约束来源、分类、状态和模拟产物。来源真实性仍依赖服务端生成 |
| P1 | INVALID_REQUEST 与澄清状态可错配，Mock 可自报正式覆盖或附带待澄清意图 | `v3.py::ChatTurnResponse` 限定 coverage=PENDING，校验错误类别、来源、身份和状态组合 |
| P2 | Vue 选项只以 curriculum_id 作 key，同 ID 不同版本会重复 | `Workbench.vue` 使用五字段组合 key。保留既有 JavaScript 请求和响应字段 |
| P2 | 已提交的历史 Schema 与当前契约可能悄然漂移 | `scripts/d01_review.py` 从当前模型和实际服务生成快照。新增确定性比对测试，历史证据保留 |
| P1 待确认 | 生产身份、会话授权以及 D02 方案主键和外键尚未定稿 | 业务迁移前由组员2、3确认五字段复合 UNIQUE、方向字典、内部行 ID、学生和会话归属。D01 只执行内存迁移基线 |

## 新增边界测试

下表记录新增用例组。运行结果均符合预期，共 33 项。输入和断言见 [测试代码](../../tests/test_d01_review.py)。

| 测试目标 | 输入条件 | 预期及实际结果 | 防止的错误 |
| --- | --- | --- | --- |
| 已知方案 ID 冲突 | 分别改变年级、专业、方向、版本，另放入满足其他条件的方案 | 4 项均返回 CURRICULUM_MISMATCH | 丢弃方案 ID 或其他字段后匹配替代方案 |
| 方向与身份缺失 | 显式 none、null、缺省方向、不存在方向、空选择 | 1 项按组合准确区分正常、未选、不存在及缺失 | 自动选择真实方向、将未选当无方向 |
| 请求和上下文身份 | 绑定方案相同或冲突，客户端注入 student_id | 1 项接受同键，拒绝冲突绑定和客户端身份声明 | 相邻方案版本或伪造身份进入可信上下文 |
| 状态变更 | 非法路径、漏值、显式 null、带值删除、澄清带版本、布尔/字符串/浮点/负版本，另测试合法 JSON 与移除 | 11 项拒绝无效输入并保留合法操作 | 误修改身份、误执行澄清、删除与置空混淆、版本强制转换 |
| 记忆分区 | pending、confirmed、deleted，mock 或 simulation 尝试确认 | 1 项验证合法状态并拒绝两类确认 | 把模拟记忆当正式记录 |
| 规划版本 | 布尔、字符串、浮点、零版本，无效状态，缺学生 | 6 项均拒绝 | 无效版本或无主计划进入契约 |
| 响应一致性 | 跨学生档案/计划、假覆盖、状态与错误码交叉、成功附澄清、模拟正式计划、已确认候选 | 8 项均拒绝 | 混淆 HTTP 语义、学生串用或模拟转正式 |
| 快照与示例 | 重新生成领域 Schema 和 OpenAPI，并重验上一轮及当前 HTTP 示例 | 1 项一致，历史有效示例通过，原非法请求仍被拒绝 | 文档、部署响应和代码漂移 |

## 回归与真实 HTTP

执行 `python -m pytest -q tests/test_d01.py`。修复前 [22 通过](../../artifacts/d01-review/baseline-pytest.txt)，修复后独立回归仍 [22 通过](../../artifacts/d01-review/regression-pytest.txt)。`python -m pytest -q` 为 [55 通过，0 失败，0 跳过](../../artifacts/d01-review/pytest.txt)。原文件差异为空。检查 `git diff --check` 通过。

执行 `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765`，再运行 `python -m scripts.d01_review`。保存 [启动日志](../../artifacts/d01-review/uvicorn.log)、[访问日志](../../artifacts/d01-review/access.log) 和 [实际请求与响应](../../artifacts/d01-review/http-results.json)。

| 场景 | 实际结果 |
| --- | --- |
| 健康检查 | 200，contract_version=v3 |
| 完整演示键 | 200，status=mock |
| 多义 | 200，CURRICULUM_AMBIGUOUS |
| 无匹配 | 200，CURRICULUM_NOT_FOUND |
| 已知方案 ID 和年级冲突 | 200，CURRICULUM_MISMATCH |
| 尚未选择方向 | 200，PROGRAM_TRACK_REQUIRED |
| 非法消息 | 422，INVALID_REQUEST |
| 客户端提交 student_id | 422，INVALID_REQUEST |

七个对话响应均通过实际生成的 JSON Schema 和 Pydantic 校验，带独立 UUID4，source=mock。领域 Schema 与 OpenAPI 的当前快照均可重现。旧例仍可用，旧快照保留为原验收证据。Vue 的 /api 代理、选择对象、请求 message/curriculum 以及响应 message 保持兼容。未执行浏览器 UI 回归。

## 旧资产与冻结状态

当前仓库、可见 Git 分支、reflog、remote 配置及相关本地项目目录未定位到原 AlgoVerse。现有 remote 指向 PathPilot 仓库。原 `/parse`、`/run`、Session、SQLite Repository、Agent 编排、异常处理及测试的复用结论仍为 BLOCKED。PathPilot 已具备独立的 Pydantic 契约、FastAPI 路由、迁移骨架和回归测试，旧代码审查属于非核心阻断。

四位组员的真实确认均为 PENDING，未达到 ACKNOWLEDGED 或 FROZEN。交接内容和反馈位置见 [团队确认单](D01-contract-confirmation.md)。组员3记录确认后方可冻结。D02 可以开展不依赖这些未决项的工作，生产主键、方案绑定及会话归属相关的表结构和外键必须等待确认。
