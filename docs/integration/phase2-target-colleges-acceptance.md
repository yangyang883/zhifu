# Phase 2 目标学院阶段验收

组员 2 来源为 `a4f0a734e660198116d58bdbd472b65982112261`，基于现有 D06 HTTP 集成 `8fbd768a7c20e8025e3d2b20d6464ee34433c8bf`。RC4 标签仍指向 `d0a0d4f4df621ac7dc316fc961d460660d08c86b`。RC4 仍为候选，现有契约测试与新增响应反序列化通过。

| 范围 | 方案 | SQLite 课程 | 覆盖 |
| --- | ---: | ---: | --- |
| 2024 信息学院 | 5 | 385 | PARTIAL |
| 2025 人工智能与数据科学学院 | 5 | 318 | PARTIAL |
| 2024 和 2025 双学士 | 4 | 282 | PARTIAL |
| 合计 | 14 | 985 | PARTIAL |

[逐项导入与字典矩阵](../../artifacts/system-v1/phase2-import.json)记录每套方案五字段键、各自课程数量、PDF、页码缺失量和交付缺口。10 套学院方案与官方字典专业及方向匹配。4 套双学士组合键不在普通字典中，来源 PDF 校验通过，项目适用性和未收录联合培养范围仍待组员 2 核实。14 套暂存均为版本 1，原始 PDF 文件哈希及页码范围通过验证，课程证据页码缺失为 0。重复导入零新增，重开可按完整键读取，注入同键内容冲突会撤销本事务先写入的另一套方案。

审核补充件的 `schema_version`、`kind`、`note` 和 14 套完整键经过运行时校验。补充件中的数值描述培养要求，学生已获得的实践、外部或分类学分需要独立可信记录，当前仍缺对应的数据入口。通识通修补充件有 330、305 条课程，两届分组全部为空。课程尚未映射到按方案适用的正式分类规则。2024 部分引用 2022 版教学计划、数字贸易最低总学分缺项、先修未提及与未收录项目均保持待核实。英语学院保留作回归。

审核 CLI 对合成修读输入分别产生 2 PASS／2 FAIL／2 UNKNOWN 和 0 PASS／2 FAIL／5 UNKNOWN，PASS 和 FAIL 均含 source_ref。两次 JSON 均通过 RC4 CreditAuditResult 反序列化。业务适配只把已确认且核验的 PASSED 课程去重传给实际审核器；其他修读状态仍可供规划输入读取。先修缺失和最低总学分缺项明确显示 UNKNOWN。

真实 HTTP 运行使用 2024 信息学院数据科学与大数据技术普通方向、文件型 SQLite、隔离测试身份及 Mock 模型。意图、审核、求解和会话持久化已贯通。求解枚举 20,000 个组合后截断，公开结果带模拟标识、硬约束问题及审核缺口。Mock 响应按 RC4 投影为 PENDING，数据和非 Mock 审核仍保持原覆盖等级。规划器当前没有毕业审核输入字段，集成层核对审核方案键并将待核验原因带入规划告警，毕业审核结论尚未改变求解排序。

## 复验

参见 [业务 API 联调说明](system-v1-api-handoff.md)，初始化命令加 `--phase2` 并使用新建的开发 SQLite 文件。目录只公开本次明示用于测试的一套方案。

```powershell
python -m backend.app.business_http --db $env:PATHPILOT_DEV_DB --phase2
python -m scripts.verify_system_workflow_http --phase2
python scripts/run_credit_audit.py --curriculum uibe-2025-080910T-none --all --practice-credits 28 --simulated
python scripts/run_credit_audit.py --curriculum uibe-2024-080910T-none --courses CMP330,UNMAPPED --simulated
python -m pytest -q
```

[实际 HTTP](../../artifacts/system-v1/phase2-http.json)及[全量回归](../../artifacts/system-v1/phase2-pytest.txt)。

未关闭事项：组员 2 核实缺项和学分事实来源，组员 3 完成正式授权确认及模拟写入隔离验收，组员 3、4 补齐多轮重算及记忆评分对比，组员 5 验证实际浏览器联调。阶段入口可使用，正式业务覆盖及系统完整验收仍为 PARTIAL。
