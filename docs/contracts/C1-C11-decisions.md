# Contracts V3 RC1 决策与验证

原始建议来自组员1审查提交 `ebfb0bd21b89ce53197dbf5a373c04ca150be1fe`。已读取 AI 交接、团队确认单、38 项探测及 61 通过 1 失败的基线日志。审查基线为 b77858b。RC 从 D03 `8a55232` 创建并继承 D02 `dc634b9`，原有数据库归属和记忆服务继续可用。组员1并行 D02 分支 `80109d1` 的 Prompt 和跨专业例子留待其针对候选验证。

| 项 | 原 A（组员1推荐） | 原 B 与未采纳 A 的影响 | 组长决策、实现与兼容影响 | 责任及确认 |
| --- | --- | --- | --- | --- |
| C1 | 扩为所谓 12 类 | 保持 8 类，由规则另识别五类，解析逻辑可能漂移 | **A**，八加五为 **13**。v3.py 新增枚举，to_v3 全映射。识别为建议，目标不可靠则澄清 | 1、3 PENDING |
| C2 | JsonValue 映射加键白名单 | 字符串化，数值类型和形状丢失 | **A**，EntityKey 与 JsonValue 保留原结构。历史普通字符串仍可用于批准键，旧的序列化子对象应重做投影。实体不作为写权限 | 1、3、4、5 PENDING |
| C3 | 结构化参数和作用域 | 自然语言字符串，无法区分生命周期 | **A**，IntentConstraint 显式 current_plan、long_term、fact、simulation。模拟保留原 scope，缺 scope 澄清。意图约束为语义，实际写入只由后端 StateDelta 执行 | 1、3、4 PENDING |
| C4 | request_id、model、可空 confidence，不加 status | 新增冗余 status，容易与澄清错误冲突 | **CUSTOM**，v3.py 和 to_v3 绑定后端 request_id、Provider model、配置 Prompt。旧 Mock 缺 request_id 仍可读，新投影总提供；Qwen 必填且适配要求执行记录 | 1、3、5 PENDING |
| C5 | 类型化近期轮次及待澄清 | 文本拼接，丢轮次切分及身份边界 | **A**，ChatContext 含近期轮、待澄清、轮号、有效状态和版本。验证学生、会话、完整方案及先前轮，限制 8 条。D04负责供给持久历史 | 1、3 PENDING |
| C6 | 扩通用路径，增加 CONFIRM、DELETE | 保留路径，仅单设 memory_action，目标无法表达 | **CUSTOM**，StateDelta 限定现有命名空间及 goal 两字段。五种生命周期操作用 BusinessAction，确认必需，计划要求精确版本。适配缺可信目标时澄清。后续执行器须查学生、方案、对象版本和授权 | 1、3、4 PENDING |
| C7 | 响应新增 ok、真实来源和顶层 Prompt/model | 真实 AI 另走端点，公共 API 无法表达真实能力 | **CUSTOM**，保留旧 mock 成功，新增 ok 与 qwen/system。模型溯源只走同 request_id 的嵌套 intent。数组字段和旧 HTTP 状态保留，Vue 增加错误封套展示 | 1、3、5 PENDING |
| C8 | RuleIssue 可选证据字段，逐步收紧 UNKNOWN | 汇总证据无法追溯单条规则 | **A**，新增来源、完整方案、核验时间和 UNKNOWN 原因。已核验规则须有来源、方案和已知结果。旧 UNKNOWN 可读，规划投影附原因及已有证据 | 2、3、4 PENDING |
| C9 | 后端映射错误码到稳定状态 | 只记日志，用户难以区分故障 | **CUSTOM**，error_mapping.py 保留实际 AI 内部码，公开稳定码和固定消息。上游 Schema/解析故障用 502，请求无效仍为 422，歧义用 200，状态/上下文冲突 409。RAG 不可用暂为 503 | 1、3、5 PENDING |
| C10 | 锁版本并放宽快照内容 | 只锁版本，升级时差异需审阅 | **B**，按组长要求保持完整相等断言。锁定 Python 3.13.4 验证的依赖，生成 RC 新快照，旧 HTTP 示例继续校验。CI 与 README 同步 | 3、5 PENDING |
| C11 | 响应与审计共享三态 | 双枚举无法明确表示正式覆盖 | **A**，共享 VERIFIED/PARTIAL/PENDING。非默认声明需同一方案审计，Mock 始终 PENDING，模拟审计不可 VERIFIED。未增加第四状态 | 2、3、5 PENDING |

新增专项 C1–C11 测试见 `tests/test_contracts_rc1.py`。旧 AI 投影的两条断言原本要求结构化转换失败和生命周期无映射，RC 改为验证原值和作用域保留、所有操作映射、未核实对象仍无法执行。快照断言迁到 RC 目录，原有 HTTP 示例继续校验。已有 Mock 覆盖、跨学生和模拟状态负例继续执行。

## 实现位置

C1–C8 和 C11 共享模型位于 [v3.py](../../backend/app/contracts/v3.py)，AI 类型投影位于 [to_v3.py](../../ai/adapters/to_v3.py)。C8 的规划适配位于 [planning/contracts.py](../../planning/contracts.py)。C7 和 C9 的 HTTP 层位于 [main.py](../../backend/app/main.py) 和 [error_mapping.py](../../backend/app/error_mapping.py)，错误展示位于 [Workbench.vue](../../frontend/src/views/Workbench.vue)。C10 的再生成入口位于 [d01_review.py](../../scripts/d01_review.py)，CI 使用 [integration-d01.yml](../../.github/workflows/integration-d01.yml)。

## 六个原始 AI 样例

创建方案保留身份线索和当前约束。目标修改保留数值。模拟保留原始约束作用域并以模拟类别传递。缺年级和方案切换保留澄清细节，跨方案冲突保留原错误。六个样例都能投影并校验，投影均不生成执行性 StateDelta。 [实际投影](../../artifacts/contracts-v3-rc1/mock-projections.json)

## 候选验证

```powershell
git fetch origin release/contracts-v3-rc1 --tags
git switch --detach contracts-v3.0-rc1
python --version
python -m pip install -r requirements-dev.txt -c constraints-contracts.txt
python -m pytest -q
python -m scripts.d01_review --schemas-only --output <临时目录>
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
```

用 Python 3.13.4 执行。另开终端运行 `python -m scripts.d01_review --output <临时目录>` 复跑 HTTP。已验证关键版本为 FastAPI 0.120.1、Pydantic 2.12.3、pytest 8.4.2、Uvicorn 0.38.0、httpx 0.28.1。完整记录见 [约束文件](../../constraints-contracts.txt)。

组员1以候选 SHA 在自己的开发分支或隔离 worktree 完成七步复验并提交 compat-SHA.md。组员2复核三态与依据，组员4复核输入输出、约束作用域和版本，组员5复核 UI 和构建。四位人工确认仍待收集。当前无真实 Qwen HTTP 集成、D04持久历史或生命周期执行验收。D03已被候选继承，后续 D03/D04 如另有开发需同步该候选后的公共契约。

[校验示例](../../artifacts/contracts-v3-rc1/examples.json) · [领域 Schema](../../artifacts/contracts-v3-rc1/contracts-schema.json) · [OpenAPI](../../artifacts/contracts-v3-rc1/openapi.json) · [真实 HTTP](../../artifacts/contracts-v3-rc1/http-results.json) · [pytest](../../artifacts/contracts-v3-rc1/pytest.txt)

## RC2

RC2 将 RuleIssue.rule_id 和 RuleIssue.message 统一为非空标识字符串，去除首尾空白并拒绝空值及纯空白。既有合法示例继续校验，新增四个空白输入断言。RC1 标签和历史快照保留。统一验证入口使用 contracts-v3.0-rc2，执行上节同样的 Schema、pytest 与 HTTP 命令。

[RC2 领域 Schema](../../artifacts/contracts-v3-rc2/contracts-schema.json) · [RC2 OpenAPI](../../artifacts/contracts-v3-rc2/openapi.json) · [RC2 真实 HTTP](../../artifacts/contracts-v3-rc2/http-results.json)

## RC3 规划与学业事实

RC3 的规划封套、修读记录、规则证据和先修目录读取见 [M-01 至 M-04 决策](M01-M04-decisions.md)。原有 C1–C11 回归继续执行。
