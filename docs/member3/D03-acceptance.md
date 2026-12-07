# 组员3 D03 验收

基线 `dc634b9e9d9efd097dbc1ade582a0278e31e944f`，独立 worktree `.integration/d03`，分支 `feature/member3-d03-memoryguard`。测试使用 Python 3.13.4 和 D02 隔离依赖。

| 项 | 结果 |
| --- | --- |
| A. CurriculumResolver | PASS，数据库驱动的唯一匹配、澄清、拒绝 |
| B. MemoryGuard 分类 | PASS，确定性分类与六个原始 Mock 样例 |
| C. 记忆作用域隔离 | PASS，多学生、历史版本、模拟与持久化候选隔离 |
| D. 合成数据库联调 | PASS，真实临时文件库写入后关闭，再打开确认状态、来源及归属 |
| E. 培养方案切换适用性 | PASS，仅判定影响与确认需求 |
| F. 原 182 项回归 | PASS，修改前基线通过，修改后全量包含原测试 |
| G. 新增 D03 专项 | 31 passed |
| H. D03 整体 | CONDITIONAL。合成及确定性验收通过，正式数据和线上调用待集成 |
| I. D04 就绪性 | CONDITIONAL。可使用已有内部接口推进合成六轮状态流；生产身份、官方来源与对应的方案迁移规则待确认 |

## 真实验证

- 开发前 `python -m pytest -q` 为 [182 passed](../../artifacts/d03/baseline.txt)；专项 `python -m pytest -q tests/test_d03_memoryguard.py` 为 [31 passed](../../artifacts/d03/specialized.txt)；最终全量为 [213 passed](../../artifacts/d03/full.txt)。
- 专项创建真实临时 SQLite 文件，启用 D02 demo 迁移和种子后分别写入长期偏好和事实候选，关闭并重新打开连接核对内容、来源、状态、模拟标志和归属。当前条件与模拟候选不会落库。方案变更后旧事实查不到于新版本，旧会话拒绝进入当前有效上下文。均使用合成数据。
- `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765` 后调用 `scripts.d01_review.verify_http`，8 个真实本机 HTTP 场景通过，7 个对话响应通过模型校验，两份公共 Schema 与集成基线一致。[HTTP 证据](../../artifacts/d03/http-results.json)
- `npm install --no-package-lock --no-audit --no-fund --ignore-scripts --fetch-retries=0` 及 `npm run build`， [Vue 生产构建通过](../../artifacts/d03/frontend-build.txt)。

本轮验证范围是后端确定性逻辑、组员1结构化 Mock 意图与合成持久化。真实 Qwen、官方培养方案、完整记忆生命周期、生产认证和浏览器交互尚未验收。公开 Schema 及默认数据库迁移序列沿用基线。

[匹配、分类、六个样例与调用关系](D03-memoryguard-design.md)

## 正式资料接入回归

本轮使用独立数据分支复跑 182 项 D02 基线及 数据接入分支各项用例（实际数量见 artifacts/official-data-integration/pytest.txt），真实 HTTP 8 场景通过。正式结构化目录仍待组员 2 核验，D03 的 Repository 解析与 MemoryGuard 范围隔离继续以现有合成场景验证。暂存数据不作为学生学业事实。

## D04 增量

现有 Resolver 和 MemoryGuard 接入真实会话编排。SWITCH 目标补全、合成目录限定、待澄清持久化及未执行的生命周期边界见 [D04 验收](D04-acceptance.md)。
