# 组员 1 与组员 3 的内部 Agent 协议

RC4 标签 `contracts-v3.0-rc4` 指向 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。以下协议供模型层与后端运行时使用，公开接口继续使用已有 RC4。

| 对象 | 实现与责任 |
| --- | --- |
| 模型请求 | `QwenProvider.chat_tools(messages, tools=…, evidence_ids=…, request_id=…, timeout=…, max_tokens=…)` |
| 模型响应 | `ai.agent_protocol.AgentModelResponse`，含正文、调用列表、服务商请求 ID、模型、Token 和耗时 |
| 工具定义 | `native_runtime.ToolDefinition`，含唯一名称、参数 Schema、作用域、只读标记及确认要求 |
| 工具调用 | `ai.agent_protocol.ToolCall`，含实际调用 ID、名称和 JSON object 参数。Provider 校验整批，Executor 再独立校验 |
| 工具回填 | `ToolResult` 含原调用 ID、执行状态、完整培养方案键、数据、证据编号及限制 |
| Agent 上下文 | `ChatContextBuilder` 生成 RC4 `ChatContext`，再传当前有效状态。身份来自服务端，发送模型前裁剪近期对话 |
| Agent 结果 | `AcademicTurn` 含回复、内部意图投影、可选审核或规划、待处理动作。正式执行成功由单独的服务器回执表示 |
| 证据 | 工具数据含可核验文件、物理 PDF 页码和 `reference`，外层完整培养方案键区分版本。只有本轮成功回填的编号可引用 |
| 错误 | `AIError` 表达模型连接、超时和校验错误。工具结果的 `invalid`、`unavailable`、`duplicate`、`failed` 意味着该调用未返回成功数据 |

原生调用是默认值。模型消息以 `as_assistant_message()` 添加，结果按原 `tool_call_id` 回填到 `role=tool` 消息。工具按当前会话过滤。会话只允许读取自己的记录和有效记忆，未绑定时只允许会话级提案和澄清。业务工具不接收学生、权限或方案归属参数。提案中的候选 ID 必须匹配服务器在同一身份、会话、版本和培养方案下保存的候选。工具文本是数据。

默认最多 4 次模型决策和 8 次工具请求，同参数调用不重复执行。决策输出上限 1400 Token，证据复核上限 320 Token。默认 45 秒预算可用 `PATHPILOT_AGENT_SECONDS` 调节至 10–90 秒。预算不足时，已完成的确定性审核、规划和可核验资料仍可展示。原结构化 JSON 协议仅在显式设置 `PATHPILOT_AGENT_PROTOCOL=json` 时使用，原生请求失败不会更换协议或回退 Mock。

例行测试如下。第一项使用假 Provider 和真实文件 SQLite，包含多工具回填、非法身份参数拒绝及超时后的可核验结果。第二项单独覆盖 Provider 原生协议的传输边界。

```powershell
python -m pytest tests/test_native_runtime.py tests/test_qwen_agent_model.py -q
```

正式动作由 `BusinessAction` 表达。先校验作用域、激活状态或候选规则，再签发短时单次授权。用户用授权令牌发起下一轮。事务内重新检查业务对象和学业状态版本，持久化业务结果及幂等回执。切换时创建新会话，旧会话与旧方案的数据仍归原范围。复用 RC4 的 `curriculum`、`session_id` 和 `plan` 表达授权执行结果。
