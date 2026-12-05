# M-01 至 M-04 候选契约决策

## M-01 规划封套

ChatTurnResponse.planning 为可空 PlanningResultPayload。原提案的 plan_candidates、planning_status、truncated、enumerated_count、infeasibility、relaxations、scenario_diff 全部移入 planning 内。封套追加 request_id、student_id、完整 curriculum、plan_version、is_simulated 和规则错误及提示。这样只需在入口校验一次可信归属。未持久化的结果可使用空 plan_version。已有 plan 表达同一版本元数据，plans 保留旧展示字段。候选继续承载评分、教学班、规则与冲突课程。截断且未找到候选时返回 UNKNOWN，穷尽才可返回 UNSAT。带 UNKNOWN 的候选保持待核验，模拟或待核验候选不能成为正式确认方案。

planning/adapter.py 提供组员 3 的参考适配。当前聊天路由仍提供 Mock 响应，实际规划调度由可信会话编排调用参考适配。组员 4 负责其分支最终适配与联调。

## M-02 修读记录

CompletedCourseRecord 包含学生、五字段方案、课程代码、显式 PASSED/FAILED/IN_PROGRESS、来源、确认状态及证据位置。正式修读查询使用 CourseRecordRepository.completed。历史记录通过 list 保留原行，completion_status 为空的记录只供补录。当前状态迁移应用于显式 D02 数据库模式。演示数据默认排除，模拟请求可明确读取。原 D02 的用户声明、核实和模拟来源保留，新增官方记录需确认及可定位证据。

## M-03 与 M-04 规则证据

RuleIssue 保留 RC2 的非空和证据一致性校验，并新增 code、course_codes、evidence_level。组员 4 用可信 PlanRequest 上的完整键适配，发现内部课程方案编号冲突即拒绝。同一请求外层的学生、请求 ID 及五字段键须与结果一致。

CoverageStatus 可由规划侧直接复用。VERIFIED 修读记录需要可追踪的校方证据。用户来源为 USER_DECLARED，确认后的自报仍为用户来源。Mock 记录为 SIMULATED。Qwen、system 及计算结果属于渠道或处理方式，不能自动提升业务数据证据等级。学分审核模块接入时只消费符合自身证据政策的 PASSED 记录。

## 先修数据协议

暂存 Schema 的 curricula[].prerequisites 含 rule_id、完整 curriculum、course_code、显式 required_courses、evidence_state 和原文证据。空数组且 VERIFIED 表示组员 2 已确认原文明确无先修。没有记录或 PENDING/PARTIAL 表示待核验。存储和读取保留空数组。公开 Schema 兼容旧包省略 prerequisites，旧包按缺失处理。组员 2 维护来源语义，组员 4 使用完整方案键调用 StagedCurriculumRepository.prerequisites，再用 prerequisite_input 适配。该读取用于联调预览，正式目录仍需正式激活机制。

## 验证与增量确认

使用 Python 3.13.4 和 constraints-contracts.txt。执行 pytest 全量，或按成员复跑下列入口。

- 组员 1 使用 tests/test_contracts_rc1.py、tests/test_intent_schema.py 复核事实及公共响应。
- 组员 2 使用 tests/test_contracts_rc3.py、tests/test_curriculum_importer.py 复核修读与先修协议。
- 组员 4 使用 tests/planning、tests/test_contracts_rc3.py 复核适配、作用域和求解状态。
- 组员 5 使用 artifacts/contracts-v3-rc3/examples.json 和 frontend 目录 npm run build 复核结构化显示。
- 组员 3 验收入口为 tests/test_d02_persistence.py、tests/test_d03_memoryguard.py、scripts.d01_review 和全量 pytest。

组员 1、2、4、5 对 RC3 SHA 的人工确认均待收集。公共契约为候选状态。
