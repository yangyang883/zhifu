# 组员 1 Agent 模型层交付

开发基线为远程 `integration/system-v1` 的 `3c920940965fc42fed69bd7385812d800dcc28d6`。公共契约标签 `contracts-v3.0-rc4` 解引用到 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。

## 组员 3 集成接口

已获取的远程分支中没有独立发布的 Agent Runtime 或内部模型协议。以下字段是组员 1 提供的单步调用接口，待对接组员 3 正式内部协议。

| 调用方向 | 接口或数据 |
| --- | --- |
| Runtime → 模型 | `QwenProvider.chat_tools(messages, tools=tools, evidence_ids=ids, request_id=rid)` |
| 系统指令 | `ai.prompts.academic_agent.SYSTEM_PROMPT` 由 Runtime 放入第一条系统消息。可信学生背景与历史消息也由 Runtime 提供 |
| 工具表 | 现有注册表提供原生 OpenAI function 形状，`parameters` 使用 Draft 2020-12，业务工具应使用封闭对象及服务端作用域内的 ID 枚举 |
| 工具请求 | `response.tool_calls` 为有序元组。每项含 `call_id`、`name`、`arguments`。一条非法请求会拒绝整批调用 |
| 结果回填 | 追加 `response.as_assistant_message()`，再按 `call_id` 为每条调用追加 `role=tool` 消息。结果由 Runtime 序列化为 JSON 字符串 |
| 最终回答 | `tool_calls` 为空时，使用 `content`。工具请求响应的 `content` 属于中间消息 |
| 证据 | Runtime 将本轮实际工具返回的证据 ID 传入 `evidence_ids`，并在结果正文中明确标注这些 ID。回答用 `[[ID]]`，模型层将白名单加入系统消息，并检查回答中的引用格式及白名单 |
| 观测 | `request_id`、`provider_response_id`、`source`、服务端模型名、`latency_ms`、Token 用量。按实际 HTTP 尝试记录一条日志，工具仅记录名称 |
| 错误 | `AIError` 保留超时、上游状态码及 `retryable`，另带调用元数据。502 和 504 为可重试的上游状态，非法工具请求和非法引用为 `E-SCHEMA-INVALID` |

每次调用最多发出一条 HTTP 请求。Runtime 负责执行、次序、并发、结果回填、轮次上限、重试策略、鉴权、业务确认及数据库。Runtime 应为每个操作发布仅包含当前真实对象的 ID Schema，并在执行前重新检查授权及对象状态，尤其是查询返回新候选之后。

原 `chat_json` 与 `IntentParser` 仍用于精确业务意图。D07 组员 1 补丁合入了解析侧的授权目标消解、局部 `goal.credit_range`、软硬分流及学分限制撤销。远程基线的 `credit_limits.py` 已使用 `constraints.credit_bounds` 作为后端存量状态键。本分支沿用该后端路径，模型侧仍以 `goal.credit_range` 表达，没有增设状态字段或双写。组员 3 可用结构化工具入口调用现有精确解析，正式业务动作继续使用服务端提供的目标。

## 原生 Tool Calling 示例

请求消息和工具定义节选。

```json
{
  "messages": [{"role":"user","content":"我校程序设计基础是多少学分？"}],
  "tools": [{
    "type":"function",
    "function":{
      "name":"FindCourse",
      "description":"按课程名查询已绑定培养方案并返回证据 ID",
      "parameters":{
        "type":"object","properties":{"title":{"type":"string","minLength":1}},
        "required":["title"],"additionalProperties":false
      }
    }
  }],
  "tool_choice":"auto"
}
```

助手调用消息与 Runtime 回填示例。

```json
[
  {"role":"assistant","content":null,"tool_calls":[
    {"id":"call_example","type":"function","function":{"name":"FindCourse","arguments":"{\"title\":\"程序设计基础\"}"}}
  ]},
  {"role":"tool","tool_call_id":"call_example","content":"{\"name\":\"程序设计基础\",\"code\":\"CMP330\",\"credits\":4,\"evidence_id\":\"catalog-CMP330\"}"}
]
```

再次请求仍传工具定义，并在 Python 侧提供 `frozenset({"catalog-CMP330"})`。合规回答示例为「本培养方案中，《程序设计基础》（CMP330）为 4 学分 [[catalog-CMP330]]。」

## 验证和限制

阿里云文档确认 `qwen-plus` 支持原生 function calling。实际端点已返回原生 `tool_calls`，并接收 `role=tool` 的结果继续生成。 [阿里云 Model Studio Function Calling](https://www.alibabacloud.com/help/en/model-studio/qwen-function-calling)

真实模型探针通过 `python -m scripts.member1.agent_model_probe` 运行，环境使用 `QWEN_BASE_URL`、`QWEN_MODEL`、`QWEN_API_KEY`。探针使用仓库已核实培养方案、现有 CreditAudit 和 Planner，学籍和候选展示均为演练。它独立调用模型接口，未连接组员 3 Agent Runtime。

引用校验保证标记中的 ID 来自本轮白名单。自然语言的完整性、语义和事实与证据的对应关系仍受模型表现影响。首轮实测曾主动附加错误的本校课程名，把缺少先修记录解读成没有先修要求，还曾输出被白名单拒绝的引用。系统指令已针对这三类普遍风险收紧，探针对空先修结果明确返回 `unknown`。真实账号、正式业务执行及组员 3 Runtime 的端到端验收要在联调时完成。

## 真实 Qwen 结果

2026-12-09 使用真实 `qwen-plus`。完整回归 `536 passed`，其中原生模型接口与既有 Provider 回归单独执行 `24 passed`。可重放的请求路径见探针。以下结果包含一次模型层逐请求下发证据白名单的实测，以及最终探针运行的上游错误。 [脱敏 JSON 证据](../../artifacts/member1-agent-model/qwen-evidence.json)

| 用例 | 观察结果 |
| --- | --- |
| 一般知识 | 零工具解释交叉验证。最终重跑仍观察到一次无证据的本校课程代码附带在末尾，此项回答质量未达标 |
| 课程与连续检索 | `FindCourse` 查得《程序设计基础》CMP330 为 4 学分，下一次调用 `Prerequisites`。后者返回 `unknown`，回答说明无法确认先修，但仍列举了未经核实的可能性 |
| 本校证据与模拟学分审核 | `CreditAudit` 和 `FindCourse` 分两次调用。回答引用 `catalog-CMP330` 说明官方课程为 4 学分，区分模拟学籍已获 4 学分及 PARTIAL 审核覆盖。回答尾部仍提出无法验证学籍的先修查询 |
| 从咨询转规划 | `Planner` 执行硬区间 6–8 并返回候选。该轮最终回答引用不合法，被模型层拒绝 |
| 跨轮调整 | 仅改上限时模型提交 6–7。Planner 返回 7 学分候选，最终回答说明先修和课表等未知条件，无法正式选课。模型把工具回填的一条候选误称为唯一可行 |
| 非法对象 ID | 真实模型对明确指定的伪造记忆 ID 返回零工具调用，未执行任何删除。离线测试另验证模型实际输出非法 ID 时会拒绝整个工具批次 |
| 工具失败与降级 | 注入目录服务不可用后，模型说明无法核实代码，继续给出函数拆分练习 |
| 并行请求、超时、502、504 | 请求序列化和错误映射通过离线传输测试。实测联合分析使用逐步调用 |

最终重跑在第一题后遭遇端点 `HTTP 400`，一次额外的脱敏诊断确认上游错误码为 `Arrearage`。该轮后续验收用例未取得新的模型输出。实际账号恢复后还需验证最终提示词的稳定性和首次规划综合回答。

## 修改文件清单

- 原生接口与提示词。 `ai/provider.py`、`ai/agent_protocol.py`、`ai/prompts/academic_agent.py`、`requirements.txt`、`requirements-dev.txt`
- D07 业务解析兼容。 `ai/intent_parser.py`、`ai/intent_schema.py`、`ai/resolution.py`、`ai/turn_context.py`、`ai/prompts/pathpilot_v1_2.py`、`ai/fixtures/cohort-switch.json`、`ai/mock_intents.json`、`ai/mock_intents_cross_major.json`
- 验收与交接。 `tests/test_qwen_agent_model.py`、`tests/test_d07_id_guard_and_credit_semantics.py`、`scripts/member1/agent_model_probe.py`、`artifacts/member1-agent-model/qwen-evidence.json`、本说明
