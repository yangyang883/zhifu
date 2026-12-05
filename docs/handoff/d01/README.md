# PathPilot D01 跨组交接

工程基线为分支 `feature/member3-d01-contracts` 的 `37c845265771abb3d47a22de2a80f406c47298eb`。D01 核心工程 PASS，公共契约正式冻结 BLOCKED，D02 CONDITIONAL。

| 交接文件 | 负责人及确认重点 |
| --- | --- |
| [AI 契约](member1-ai-contract.md) | 组员1确认上下文、八类意图、Prompt 版本、来源、错误分类与历史草稿 |
| [规则与数据契约](member2-rule-data-contract.md) | 组员2确认五字段、方向码、版本、数据来源和审核结果边界 |
| [规划契约](member4-planner-contract.md) | 组员4确认候选结构、约束、版本及未知和无解语义 |
| [前端契约](member5-frontend-contract.md) | 组员5确认请求与响应、澄清、错误及记忆展示 |
| [D02 前置决策](contract-decisions.md) | 组员2、3优先确认主键和归属，组员4、5核对下游影响 |

## 运行与验收

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8765
```

服务启动后，在另一终端运行 `python -m scripts.d01_review` 可重新采集 HTTP 与 Schema 证据。核心代码见 [模型](../../../backend/app/contracts/v3.py)、[培养方案匹配](../../../backend/app/curriculum_resolver.py)、[路由](../../../backend/app/main.py)、[SQLite 迁移基线](../../../db/migrations/001_d01_baseline.sql)。模型快照见 [领域 JSON Schema](../../../artifacts/d01-review/contracts-schema.json) 和 [OpenAPI](../../../artifacts/d01-review/openapi.json)。

基线原 22 项测试及全量 55 项测试通过，真实 HTTP 8 项通过，覆盖健康检查、正常 Mock、多义、未选方向、无匹配、冲突及非法请求。七条对话响应通过实际 Schema 与 Pydantic 校验。Vue 字段兼容性已核对，浏览器界面回归尚未执行。详见 [二次审查报告](../../member3/D01-review.md) 和 [实测记录](../../../artifacts/d01-review/http-results.json)。

## 组员1草稿

在本轮开始时用只读 Git 命令再次核实，不可达树 `3f916819d4aba64d83b4da60e74d34f8aca1f70a` 仍可读取路径，其中含 `ai/providers.py`、`ai/schemas.py`、`ai/tests/test_parse.py`、`artifacts/member1/d01-intent-examples.json` 及生成脚本。另一层对象引用情况见 [审查报告](../../member3/D01-review.md)。Git 不可达对象可能被后续维护回收，当前存在也不代表完整草稿都可恢复。本轮保留现状，未恢复文件、未创建引用、未运行 gc 或 prune。等待组员1决定是否需要留存。

## 冻结与 D02

四位成员均为 PENDING。请在各自 ACK 小节记录审核提交、范围、反馈和证据，再同步到 [团队确认单](../../member3/D01-contract-confirmation.md)。已有字段及语义变更须由相关生产者和消费者确认，再同步模型、Schema、示例和测试。原 AlgoVerse 源码尚未定位，资产复用待核查。

D02 正式业务迁移等待五字段唯一约束、无方向编码、版本历史、学生到方案版本绑定、会话到学生归属与转专业失效原则确认。过渡期可做不依赖这些决定的设计和测试准备。
