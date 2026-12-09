# D07 真实 Qwen 语义稳定性验收

基线 befd8e6b1a2921d4793ac73406da46ff3b89b144，本轮已补推并确认该历史提交对应的远程分支。统一集成仍以 0b9321f1bcb5dc2aea081db73c0efba1cb2fad80 为基线，D06 头为 2afb803ddf7160a821b54faba30e72c8887ed57b。RC4 标签保持 d0a0d4f4df621ac7dc316fc961d460660d08c86b。

对上一轮 11 个原始请求做同条件复现。原始上一轮未记录模型正文，本次补采的是复现输出。before 和 after 文件均包含真实 qwen-plus 输出、解析字段、请求追踪、HTTP 状态和 Planner 输入。Prompt 版本 v1.2.6，指纹从 6af42ce1f362 变为 9f3ba4859e74。模型配置和真实学生数据未写入。

| 复现轮次 | 失败位置和实际值 | 预期及修复 | 确定性回归 |
| --- | --- | --- | --- |
| 目标改为 15 | _validate，goal.credit_target 为整数 15，顶层 partial 为布尔 true | 将等价别名移至 goal.target_credits，布尔 partial 移至 goal.partial | replay[2] |
| 长期类别偏好 | _validate，constraints.0.key 为 preference_general_education_first | 映射为内部 preferred_course_groups，只在用户点名且当前目录匹配时生成课程类别候选 | replay[3] |
| 必须 6 至 8 | _validate，goal.credit_range 是整数数组，goal.scope 是 current_plan | 内部接收区间，移除等价作用域冗余，明确文字限制由已有 Gateway StateDelta 路径落实 | replay[6] |
| 固定 3 | _validate，goal.credit_target 为整数 3 | 修复别名，明确必须句型以硬范围传入 | replay[7] |
| 取消限制 | _validate 根校验，REMOVE_CONSTRAINT 与空列表及澄清状态并存 | 规整未解析移除至 CLARIFY，明确的学分撤销可按现有状态实施 | replay[8] |

18 学分失败根因是模型正确填入 goal.target_credits，但错误地要求正式确认，原 Gateway 未产生 StateDelta。修复仅覆盖当前规划目标及用户明说的数字，正式生命周期动作仍保留授权门禁。

修复后原 11 轮实际 Uvicorn 调用：11 次首次模型调用均有返回且通过内部结构校验，无格式修复重试，0 次 HTTP 502，8 轮业务响应及 3 轮澄清。8 个业务响应中第六轮只消费已生效的当前软目标，待确认类别偏好保持不生效。20 学分上限、15 学分下限、非法区间及独立含糊切换均未补做真实 Qwen 验收。软目标取消已接入，未在本轮真实 11 轮中验证。

文件 SQLite 与真实 Planner 记录显示 18→15 生效，状态依次 0→1→2。硬范围 6–8→3–3→撤销时版本 2→3→4→5，候选分别为 8/8 和 3/3 学分，软目标仍为 15。含糊请求转澄清。真实类别偏好生成 9e788a4e-b5ab-5338-880c-34a89c66941c，状态 pending，后续实际求解输入类别列表为空。确认该条记忆时模型仍要求澄清。确认、恢复、删除及类别评分尚未通过。

正式确认轮为目标澄清，两种可信候选正式拒绝的业务门禁仍未独立验证。此前独立 timeout 504 与非法 JSON 502 注入回归保持通过，越权会话真实 HTTP 403。合法确认、回滚及浏览器不计入本轮通过率。

全量 pytest 483 通过，规划评测 14/14。复验入口为 python -m scripts.verify_d07_qwen_http，D07_OUTPUT 可指定证据文件。RC4 保持候选。
