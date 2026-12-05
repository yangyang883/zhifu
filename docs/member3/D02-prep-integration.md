# D02-Prep 独立集成

在 `integration/d01` 验证。组员3开发分支及旧未跟踪审查报告保留在原工作区。数据和后端从已经验收的 `3796b1878fe136b2d07dd9ae23327636d296dd2e` 起步，其中组员2数据模型来自 `b77858ba3e67e94ef0192021ed075e1781cca4db`。

| 模块 | 来源及改动 | 验证与回退 |
| --- | --- | --- |
| 组员3后端 | feature/member3-d01-contracts 本地基线 `3796b18` | 公共回归、统一 OpenAPI 和真实 HTTP。基线仍保留在原分支 |
| 组员2数据规则 | `b77858b`，从组员3基线继承 | CreditAuditResult 测试参与联合回归。正式来源语义仍待组员2确认 |
| 组员1 AI | feature/member1-d01-ai `f9b9bb5d8486a6491ee9011aa01d9a0b523e40fc`，导入 ai/、交付说明和测试 | 独立 48 项与联合回归。回退用此集成提交的逆提交，成员分支独立保留 |
| 组员4规划 | fix/planning-review-fixes `0278d48382c0685cb9d9108b2a13f8c81cd7a34a` 为实现候选，追加 feature/planning-d7 `531f67ac4dd6b90d2f50c9771fe158c0911f4bc2` 的三个端到端跨方案断言 | 独立 52 项、联合回归及 D7 跨方案断言。并行分支未直接合并。回退方式为回退独立导入提交。D7 评测工具未纳入 |
| 组员5前端 | 现有工作台随 `3796b18` 继承，未发现独立远端交付 | 本地 Vite 构建。浏览器和独立交付 PENDING |

首次联合回归为 161 通过、1 失败。规划旧测试需要构造绕过入口的非法结构。公共 CurriculumKey 提前拒绝空白 ID。本轮在集成分支先断言公共模型拒绝，再使用 model_construct 构造内部防御用例，原求解器断言继续验证。其余规划源文件沿用组员4版本。

## AI 边界

新增组员3内部适配 `backend/app/intent_boundary.py`，完整保存原始强类型 IntentResult 和溯源数据，由可信的 ChatContext 提供请求关联和培养方案。适配成果为提案、模拟、只读、澄清或拒绝。现有 Mock HTTP API 的合约保持兼容，尚未将真实 AI 调用接入 HTTP。

| 异议 | 本轮处置及后续 |
| --- | --- |
| C1 | 保留 intent-v1 的操作枚举。方案切换必须澄清，方案或记忆生命周期操作需要确认目标和版本 |
| C2–C3 | 保留实体、课程引用、目标及约束参数和作用域，内部传递无需降维成文本 |
| C4 | 保存 request_id、source、model、prompt_version、confidence 和模型状态。不同 request_id 拒绝 |
| C5 | 保留原有 ChatContext。续接历史轮次的生产者与输入结构待组员1、3确认 |
| C6 | 有可信作用域才产生提案。跨键拒绝，模拟单独分类，无写库能力 |
| C7 | 保留内部真实来源，对外 Mock HTTP 契约沿用。真实成功响应尚待集成 |
| C8 | 数据模型保留审核证据。规划 RuleIssue 到公共最小模型仍会有证据投影差异 |
| C9 | 错误原码保留于内部拒绝结果。公共错误映射待确认 |
| C10 | 沿用明确的 422 描述，在统一 Python 3.13.4 下验证公共快照 |

六个原始 Mock 样例逐项检查预期分流、澄清问题及结构化载荷保真。创建规划示例的专业名称未映射成可信代码，因此澄清。更新目标是提案，模拟只读，未明确年级与切换方案均澄清，跨年级错误拒绝。生产多轮上下文、真实 Qwen、写状态和正式接口版本仍待实现及相关成员复验。

## 七表与 Repository 实验

```mermaid
erDiagram
    CURRICULA o|--o{ STUDENTS : current_binding
    CURRICULA o|--o{ CHAT_SESSIONS : scoped_version
    STUDENTS ||--o{ CHAT_SESSIONS : owns
    STUDENTS ||--o{ COURSE_RECORDS : owns
    STUDENTS ||--o{ STUDENT_MEMORY : owns
    STUDENTS ||--o{ PLAN_VERSIONS : owns
    CURRICULA ||--o{ COURSE_RECORDS : historical_version
    CURRICULA ||--o{ CURRICULUM_RULES : contains
    CURRICULA o|--o{ STUDENT_MEMORY : scoped_version
    CURRICULA ||--o{ PLAN_VERSIONS : scoped_version
```

`backend/app/d02_experiment.sql` 仅用于合成数据实验，位于正式迁移目录外。课程方案有内部行主键与非空五字段 UNIQUE。显式 `none` 区分模拟目录中的无方向，未匹配学生保留 nullable 方案外键。会话保存学生和特定版本。规则、记录和计划指向保留的版本行。

Repository 接口包含按完整键查询方案、按学生和会话查询版本、作用域内写记录，以及按学生和版本读取课程。调用方提供已认证学生并拥有事务。每个实验连接启用外键。测试覆盖幂等初始化后保留数据、拒绝无效外键、拒绝 NULL 方向和重复键、两个版本并存、两个学生读取隔离、跨学生拒绝写入以及重复写导致事务回滚。正式版本不可变规则、版本迁移、数据来源和转专业适用范围仍需组员2确认。正式持久化与权限执行尚未接入。

## 复跑

使用 Python 3.13.4 和 `artifacts/d01.5/versions.txt` 中的已验证约束。运行 `python -m pytest -q`、`python -m pip check`、`npm run build`。启动本机 Uvicorn 后复用 `scripts.d01_review.verify_http`。证据保存在 `artifacts/d02-prep/`。CI 工作流使用相同 Python 和 Node 版本。GitHub Actions 尚未运行。
