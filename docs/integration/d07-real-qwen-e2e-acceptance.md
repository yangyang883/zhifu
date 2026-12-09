# D07 真实 Qwen HTTP 验收

状态 PARTIAL。使用 D06 远程基线 2afb803ddf7160a821b54faba30e72c8887ed57b，统一集成远程为 0b9321f1bcb5dc2aea081db73c0efba1cb2fad80。实跑代码随后以 c47b88ac9235ff644f4ecc74d6ca195a13618aa3 提交。RC4 保持候选，标签目标 d0a0d4f4df621ac7dc316fc961d460660d08c86b。

通过 Uvicorn 与文件 SQLite，使用 2025 级人工智能与数据科学学院数据科学与大数据技术普通方向。修读记录为合成 SIMULATED，在实际正式学分审核中不计入核验学分。目录类别来自该方案。模型 qwen-plus，Prompt pathpilot-intent-v1.2.6，指纹 6af42ce1f362。最终一次证据运行 11 次真实 Provider 调用，业务成功 4、澄清 2、失败 5。各轮脱敏响应、真实 Provider 耗时、HTTP 耗时、Planner 请求及 SQLite 快照见 d07-real-qwen-http.json。此前诊断运行及独立探针未计入这 11 次。

| 验收项 | 结果 |
| --- | --- |
| 第 1 轮真实学分审核 | PASS。CREDIT_AUDIT 和 PARTIAL 审核结果，1 FAIL 与 7 UNKNOWN。 |
| 第 2、6 轮真实规划 | PARTIAL。两轮均触发实际求解并返回 OK。第 2 轮期望的软目标未在数据库生效，第 6 轮没有已确认偏好可用。 |
| 第 3 轮目标修改 | FAIL。真实模型输出被 schema 拒绝，HTTP 502，状态不变。 |
| 第 4、5 轮类别偏好和确认 | BLOCKED。类别偏好输出返回 502，确认请求澄清。没有生成 memory_id。组员 1、3、4 仍需完成类别偏好及同条记忆的业务路径。 |
| 硬学分三轮 | FAIL。真实模型输出被 schema 拒绝，未调用 Planner。已保留 D06 合成完整课表的硬约束回归及目标学院 Mock HTTP 证据。 |
| 含糊请求 | FAIL。“随便看看”被分流到规划，未要求澄清。 |
| 正式确认 | PARTIAL。确认请求返回澄清，未写入规划。必要硬约束 UNKNOWN 和模拟候选的两条明确执行拒绝路径尚未独立验收。 |
| 越权会话 | PASS。真实 HTTP 返回 403。 |
| 超时和非法输出 | PASS。2 项独立故障注入返回 504/502，证明状态版本不变且 chat_turn_state 零写入。真实系统 502 单独计数。 |
| 培养方案缺失、浏览器端到端 | 未执行。 |

修复 HTTP 网关向 RC4 投影时丢失实际 ModelResponse 的异常，并阻止 require_confirmation 的意图附带可执行状态变更。最终证据中没有 HTTP 500，所有轮次学生状态版本保持 0，6 个被处理的会话轮次写入 SQLite。真实模式没有 Mock 回退。

从仓库根目录运行 python -m scripts.verify_d07_qwen_http。沿用现有本地 Qwen 配置。脚本启动隔离真实 Uvicorn、初始化合成学生及持久化 SQLite，并记录证据。锁定环境 pytest 478 项通过，规划评测 14/14。正式工作流和浏览器验收仍待完成。
