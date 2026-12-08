# 统一集成分支 `integration/system-v1` 独立核验与 F/G 真实联调取证报告（组员 4）

> 核验时间：2026-12-08  
> 核验人：组员 4（规划求解模块 `planning/` 负责人）  
> 被核验分支与提交：`origin/integration/system-v1` 顶端 `8fbd768a7c20e8025e3d2b20d6464ee34433c8bf`（`feat(integration): connect persisted RC4 turns to the real planner`）  
> 文档定位：补充统一集成分支中的真实调用证据，完成 `docs/integration/system-v1-acceptance.md` 中 F/G 项组员 4 半边的真实路径取证与精确缺口登记。

---

## 1. 核验范围与基线

### 1.1 提交谱系复核

在只读主工作树执行 `git merge-base --is-ancestor` 核验，确认 `8fbd768a7c20e8025e3d2b20d6464ee34433c8bf` 祖先关系如下：

| 关键提交 | 含义 | `git merge-base --is-ancestor <sha> 8fbd768` 退出码 | 核验结论 |
| --- | --- | --- | --- |
| `c08a503bcb6891d6508be5d9cf35b0143fbcc238` | 组员 4 `feature/member4-planning` | `0` | 已合入（经合并提交 `5510080`） |
| `d0a0d4f4df621ac7dc316fc961d460660d08c86b` | `contracts-v3-rc4` 契约标签基线 | `0` | 已合入 |
| `11872a91943541a1bf6fa5642ea7d5b6d17412d9` | 组员 2 `fix/course-prereq-p0`（英语学院 Phase 1） | `0` | 已合入（经 `2efa3e7`） |
| `a4f0a734e660198116d58bdbd472b65982112261` | 组员 2 Phase 2 目标学院数据与 `CreditAudit` | `1` | **未合入** `integration/system-v1` |

原始命令与输出：

```text
> git rev-parse HEAD
c08a503bcb6891d6508be5d9cf35b0143fbcc238
> git log -1 --oneline 8fbd768
8fbd768 feat(integration): connect persisted RC4 turns to the real planner
> git merge-base --is-ancestor c08a503 8fbd768  -> exit 0
> git merge-base --is-ancestor d0a0d4f 8fbd768  -> exit 0
> git merge-base --is-ancestor 11872a9 8fbd768  -> exit 0
> git merge-base --is-ancestor a4f0a73 8fbd768  -> exit 1
```

### 1.2 我方模块漂移核验（`planning/`、`tests/planning/`、`eval/`）

执行 `git diff c08a503 8fbd768 -- planning/ tests/planning/ eval/`，结果**并非完全为空**：`tests/planning/` 与 `eval/` 零漂移，`planning/` 中仅 `planning/adapter.py` 存在 1 处 5 行新增 / 1 行修改的合并差异（来源：组员 3 提交 `2facdc8` `feat(data): validate and stage versioned prerequisite extracts`，在合并 `5510080` 解决 `planning/adapter.py` 冲突时保留）。

完整 diff 原文：

```diff
diff --git a/planning/adapter.py b/planning/adapter.py
index beaf072..668578c 100644
--- a/planning/adapter.py
+++ b/planning/adapter.py
@@ -641,10 +641,14 @@ def prerequisite_input(
 ) -> list[PrerequisiteRule]:
     """兼容入口：校验归属并将暂存先修记录列表转为 PrerequisiteRule 列表（完整保留空前置课程已核实记录）。"""
     valid_ctx_key = _validate_curriculum_key_complete(context.curriculum, "培养方案上下文")
+    catalog = {course.course_code for course in context.courses
+               if course.curriculum_id == valid_ctx_key.curriculum_id}
     rules: list[PrerequisiteRule] = []
     for record in records:
         if record.curriculum != valid_ctx_key:
             raise ScopeError("Prerequisite does not belong to the planning context")
+        if record.required_courses is None:
+            continue
         evidence = getattr(record, "evidence", None)
         source_ref = (
             f"{evidence.file}#page={evidence.page}"
@@ -657,7 +661,7 @@ def prerequisite_input(
                 course_code=record.course_code,
                 required_courses=list(record.required_courses),
                 curriculum_id=record.curriculum.curriculum_id,
-                evidence_state=record.evidence_state,
+                evidence_state=(record.evidence_state if set(record.required_courses) <= catalog else "PENDING"),
                 source_ref=source_ref,
             )
         )
```

**差异评估结论（可接受 / 无回归风险）**：

1. `if record.required_courses is None: continue`：Phase 1 暂存数据中 607 门 `UNMENTIONED` 课程的 `required_courses` 为 `None`；若不跳过，原代码 `list(record.required_courses)` 会触发 `TypeError`。跳过后该课程在 `planning/hard_rules.py::_check_prerequisite_met`（L356-359）命中 `if not rules:` 分支，严格返回 `PREREQUISITE_MET = UNKNOWN`（"缺少先修规则数据"），不违背未知项保守原则。
2. `evidence_state=(record.evidence_state if set(record.required_courses) <= catalog else "PENDING")`：当先修规则引用的前置课程不在当前培养方案目录 `catalog` 中时，将其证据状态降级为 `PENDING`，在 `planning/hard_rules.py`（L369-374）触发 `PREREQUISITE_MET = UNKNOWN`，防止对未入目录前置课误判 `PASS`/`FAIL`；`tests/test_course_prereq_integration.py`（L95-97）已覆盖该断言。
3. 组员 4 全量 `tests/planning/` 用例与 `eval/run_planner_eval.py` 14/14 全部通过，**确认核心求解、硬规则、软评分、放宽建议与情景模拟逻辑零漂移**。

### 1.3 运行环境、工作树隔离与源 PDF 提取清单

- **解释器**：`D:\anaconda3\python.exe`（`Python 3.13.5 | packaged by Anaconda, Inc. | [MSC v.1929 64 bit (AMD64)]`）。
- **锁定依赖（复核版本，未安装任何新依赖）**：每条命令前均显式执行 `$env:PYTHONNOUSERSITE=''`，实测版本 `fastapi 0.120.1`、`starlette 0.49.3`、`pydantic 2.12.3`、`pytest 8.4.2`、`uvicorn 0.38.0`（对齐 `constraints-contracts.txt`）。
- **隔离工作树**：主工作树 `C:\Users\yunz\OneDrive\桌面\文件夹\自然语言处理\期末\zhifu` 全程保持在 `feature/member4-planning`（`c08a503`）且只读未改；全部实跑在临时分离头指针工作树 `..\zhifu-integ-v1`（`8fbd768`，`sparse-checkout` 排除 `/data/curriculum-source/2024/` 与 `/data/curriculum-source/2025/`）和临时目录 `..\zhifu-integ-tmp` 中执行，验后全部清理。
- **源 PDF 临时提取清单**（供 `import_bundle` SHA-256 哈希与真实暂存导入复核，取自 `origin/data/uibe-curriculum-2024-2025`，验后随临时目录删除）：

| 提取源路径（`origin/data/uibe-curriculum-2024-2025`） | 字节数 | 实测 SHA-256 | 与 `data/course_prereq.sample.json` 一致性 |
| --- | --- | --- | --- |
| `data/curriculum-source/2024/07_英语学院本科培养方案.pdf` | `660477` | `b9794cef9d97efdd190ed3ee7342ae183d0f29bac0da5460cbd00275f7ab89a9` | 完全一致 |
| `data/curriculum-source/2025/06_英语学院本科培养方案.pdf` | `1166019` | `4662e95a476b7926eab6c93c17be5c3d985e233fee3250d32a97cd2d3d5e7d51` | 完全一致 |

### 1.4 责任边界声明

- 本报告仅代表**组员 4（规划求解模块 `planning/`）**对 `integration/system-v1`（`8fbd768`）执行独立核验并补充验收表 **F/G 项我方半边**真实联调证据。
- 验收表中的 **E（学分审核链路，组员 2/3）**、**H–K（正式切换/确认/回滚与写入隔离，组员 3）**、**L（真实 HTTP 生产身份与完整编排，组员 3）**、**M（浏览器前端联调，组员 3/5）**、**N（真实 Qwen 网关多轮运行，组员 1/3）** 均不属组员 4 签发权限，本报告只如实记录现状与可观测缺口，不替代上述责任人下结论。
- 最终是否满足合入 `main` 条件，由**组员 3**按全组验收门槛统筹判定。

---

## 2. 全量测试与评测结果

所有命令均在 `..\zhifu-integ-v1`（`8fbd768`）中执行，均前置 `$env:PYTHONNOUSERSITE=''`：

| 检查项 | 执行命令 | 退出码 | 结果与耗时 |
| --- | --- | --- | --- |
| 全量测试（排除 Qwen Provider） | `D:\anaconda3\python.exe -m pytest tests --ignore=tests/test_qwen_provider.py -q` | `1` | `442 passed, 1 failed in 58.91s`（唯一失败为 `tests/test_phase1_import.py::test_phase1_file_database`，见下方说明） |
| 规划器 14 项评测 | `D:\anaconda3\python.exe eval/run_planner_eval.py` | `0` | `共 14 条，通过 14 条，失败 0 条`（14/14 PASS） |
| HTTP 工作流单测 | `D:\anaconda3\python.exe -m pytest tests/test_system_workflow_http.py -v` | `0` | `1 passed in 3.68s` |
| 独立暂存导入复核（带提取的 2 份真实 PDF） | `D:\anaconda3\python.exe ..\zhifu-integ-tmp\run_fg_evidence.py`（调用 `import_bundle`） | `0` | 首次 `["staged"]*6`，重开复导 `["unchanged"]*6`，6 方案 / 641 课 / 34 明确先修 / 607 未提及 |

**关于全量测试总数与唯一失败的诚实说明**：

1. **用例总数核对**：`docs/member3/D06-acceptance.md` 记录全量通过数为 `452`；本次按约束 `--ignore=tests/test_qwen_provider.py` 跳过该文件中 9 条用例（`443 + 9 = 452`），口径完全一致。
2. **唯一失败原因**：`tests/test_phase1_import.py::test_phase1_file_database` 硬编码读取 `ROOT / "data/curriculum-source"` 中的 `2024/07_英语学院本科培养方案.pdf`，而本次按环境硬约束对临时工作树启用 `sparse-checkout` 排除了 `2024/` 与 `2025/` PDF 目录，因此抛出 `ValueError: Duplicate, missing or out-of-scope source: 2024/07_英语学院本科培养方案.pdf`。随后我们用 `git show` 从 `origin/data/uibe-curriculum-2024-2025` 将 2 份英语学院 PDF 提取至临时源目录并执行 `import_bundle(..., apply=True)`，两份 PDF 的 SHA-256 哈希、6 条方案暂存、重开复导幂等（`unchanged` x 6）及 641/34/607 计数均完全通过。
3. **未运行项说明**：`tests/test_qwen_provider.py` 按约束排除未运行；未运行前端 `npm run build` 及浏览器人工测试。

### 2.1 原始输出原文

#### 全量 pytest 输出

```text
=== PYTEST FULL ===
........................................................................ [ 16%]
........................................................................ [ 32%]
........................................................................ [ 48%]
........................................................................ [ 65%]
........................................................................ [ 81%]
.......................................F................................ [ 97%]
...........                                                              [100%]
================================== FAILURES ===================================
__________________________ test_phase1_file_database __________________________

tmp_path = WindowsPath('C:/Users/yunz/AppData/Local/Temp/pytest-of-欧阳韵姿/pytest-19/test_phase1_file_database0')

    def test_phase1_file_database(tmp_path):
        database = tmp_path / "stage.sqlite"
        with connect(database) as connection:
>           first = import_bundle(connection, SAMPLE, SOURCE, apply=True)
                    ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

tests\test_phase1_import.py:20: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _

connection = <sqlite3.Connection object at 0x0000018D90037970>
bundle_path = WindowsPath('C:/Users/yunz/OneDrive/桌面/文件夹/自然语言处理/期末/zhifu-integ-v1/data/course_prereq.sample.json')
source_root = WindowsPath('C:/Users/yunz/OneDrive/桌面/文件夹/自然语言处理/期末/zhifu-integ-v1/data/curriculum-source')

    def import_bundle(connection, bundle_path, source_root, *, apply=False):
        raw = Path(bundle_path).read_bytes()
        decoded = json.loads(raw)
        bundle = (phase1_bundle(decoded) if isinstance(decoded, dict) and decoded.get('schema_version') == PHASE1
                  else ImportBundle.model_validate_json(raw))
        root = Path(source_root).resolve()
        sources = {}
        for source in bundle.sources:
            path = (root / source.file).resolve()
            if source.file in sources or not path.is_relative_to(root) or not path.is_file():
>               raise ValueError(f"Duplicate, missing or out-of-scope source: {source.file}")
E               ValueError: Duplicate, missing or out-of-scope source: 2024/07_英语学院本科培养方案.pdf

backend\app\db\importer.py:36: ValueError
=========================== short test summary info ===========================
FAILED tests/test_phase1_import.py::test_phase1_file_database - ValueError: D...
1 failed, 442 passed in 58.91s
PYTEST_FULL_EXIT=1
```

#### `eval/run_planner_eval.py` 输出

```text
=== PLANNER EVAL ===
评测完成：共 14 条，通过 14 条，失败 0 条。
结果已写入：eval\results\solver_eval.csv
  - EVAL-01 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201', 'SIM-CS202'], ['SIM-CS202', 'SIM-CS203']]
  - EVAL-02 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201']]
  - EVAL-03 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-04 (sim-cs-2024): PASS | status=UNSAT, candidates=[]
  - EVAL-05 (sim-fin-2024): PASS | status=OK, candidates=[['SIM-FIN201', 'SIM-FIN202'], ['SIM-FIN201']]
  - EVAL-06 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS201', 'SIM-CS202']]
  - EVAL-07 (sim-cs-2024): PASS | label=SCENARIO, persisted=False, sim_status=UNSAT, credit_delta=-7.0
  - EVAL-08 (sim-cs-2024): PASS | status=INVALID, candidates=[]
  - EVAL-09 (sim-fin-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-FIN201']]
  - EVAL-10 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F2'], ['SIM-F1']]
  - EVAL-11 (sim-fair-2025): PASS | status=OK, candidates=[['SIM-F1'], ['SIM-F2']]
  - EVAL-12 (sim-cs-2024): PASS | status=INSUFFICIENT_CANDIDATES, candidates=[['SIM-CS101']]
  - EVAL-13 (sim-cs-2024): PASS | status=OK, candidates=[['SIM-CS201'], ['SIM-CS101', 'SIM-CS201']]
  - EVAL-14 (sim-two-2024): PASS | initial=UNSAT, suggestions=2, step=2
EVAL_EXIT=0
```

#### `tests/test_system_workflow_http.py` 输出

```text
=== WORKFLOW HTTP TEST ===
============================= test session starts =============================
platform win32 -- Python 3.13.5, pytest-8.4.2, pluggy-1.7.0 -- D:\anaconda3\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\yunz\OneDrive\桌面\文件夹\自然语言处理\期末\zhifu-integ-v1
plugins: anyio-4.14.2
collecting ... collected 1 item

tests/test_system_workflow_http.py::test_persisted_http_planning PASSED  [100%]

============================== 1 passed in 3.68s ==============================
HTTP_TEST_EXIT=0
```

---

## 3. 真实 HTTP 工作流复现

### 3.1 真实调用路径梳理

通读 `backend/app/business_http.py`、`backend/app/orchestrator.py`、`backend/app/planning_workflow.py`、`backend/app/intent_gateway.py` 与 `scripts/verify_system_workflow_http.py`，当前集成分支 `8fbd768` 的 HTTP 业务调用链为：

```text
HTTP POST /chat/turn (backend/app/business_http.py:86-115)
  ├─ development_identity()：校验 PATHPILOT_IDENTITY_MODE=isolated-dev 与 Bearer Token（缺配置 503，错凭据 401）
  ├─ 校验 session_id 与 X-State-Version（缺失/非法 422）、校验请求 curriculum 不越权（403）
  ├─ 构造 IntentParser(mode="mock", table=MockTable(["请规划下学期", "查学分"])) + MockIntentGateway
  └─ AgentOrchestrator(db, MockIntentGateway(parser), planning=partial(planning_workflow, synthetic_catalog=demo_catalog())).turn(...)
        ├─ ChatContextBuilder.build()：从 SQLite 读学生、会话、五字段 CurriculumKey、chat_turn_state 与 confirmed 长期偏好
        ├─ 校验 state_version（不匹配抛 ConflictError -> HTTP 409）与会话归属（越权抛 ScopeError -> HTTP 403）
        ├─ MockIntentGateway -> IntentParser.parse -> ai.adapters.to_v3.project_to_v3 -> StateDelta
        ├─ apply_deltas() 校验 WRITABLE 白名单与版本号
        ├─ planning_workflow(db, context, intent, updated, synthetic_catalog=catalog)
        │     ├─ 有匹配的 synthetic_catalog 时走合成目录（is_simulated=True）；否则读 StagedCurriculumRepository(db).payload(key) 与 prerequisites(key)
        │     ├─ 从 context.effective_state（scope="long_term"）与 state 映射 SoftPreferences（target_credits / avoid_early_morning / prefer_free_friday）
        │     ├─ CourseRecordRepository(db).completed() -> planning.adapter.completed_input()
        │     ├─ planning.solver.solve(request, catalog)（UNSAT 时调 planning.relaxation.suggest_relaxations）
        │     └─ planning.adapter.planning_payload(result, request, relaxations=relaxations) -> RC4 PlanningResultPayload
        ├─ 附带 audit_unavailable(context.curriculum) -> issues[0] = AUDIT_UNAVAILABLE (UNKNOWN)，audit = None
        └─ 单事务持久化 state_version、记忆候选与 chat_turn_state 历史，返回 ChatTurnResponse
```

### 3.2 真实 Uvicorn 实跑输出原文

注意：直接运行 `python scripts/verify_system_workflow_http.py` 若未设 `PYTHONPATH='.'` 会报 `ModuleNotFoundError: No module named 'backend'`；按 `docs/integration/system-v1-api-handoff.md` 口径设置 `$env:PYTHONPATH='.'`（或 `python -m scripts.verify_system_workflow_http`）启动本地 Uvicorn `127.0.0.1:18765` 实跑通过（退出码 `0`，脚本 `finally` 块自动终止 Uvicorn 进程）。

执行命令：

```powershell
Set-Location ..\zhifu-integ-v1
$env:PYTHONNOUSERSITE=''
$env:PYTHONPATH='.'
D:\anaconda3\python.exe scripts/verify_system_workflow_http.py
```

实跑输出原文：

```text
INFO:     Started server process [57060]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:18765 (Press CTRL+C to quit)
```

```json
{
  "health": [
    200,
    {
      "status": "ok",
      "contract_version": "v3",
      "service": "PathPilot"
    }
  ],
  "unauthenticated": [
    401,
    {
      "detail": "Development bearer token required"
    }
  ],
  "create_session": [
    201,
    {
      "session_id": "31b81f5218794879b820bd8d016cce53",
      "state_version": 0
    }
  ],
  "unowned_session": [
    403,
    {
      "request_id": "6aa32bded3a145deb6b7f0fc9c6d7bb5",
      "session_id": null,
      "student_id": null,
      "status": "error",
      "curriculum": null,
      "coverage": "PENDING",
      "message": "\u8bf7\u6c42\u4f5c\u7528\u57df\u6216\u7248\u672c\u51b2\u7a81\u3002",
      "plans": [],
      "issues": [],
      "intent": null,
      "state_delta": [],
      "profile": null,
      "memory_candidates": [],
      "plan": null,
      "clarification": null,
      "error": {
        "code": "FORBIDDEN",
        "message": "\u8bf7\u786e\u8ba4\u4f1a\u8bdd\u548c\u72b6\u6001\u7248\u672c\u3002"
      },
      "source": "system",
      "audit": null,
      "planning": null
    }
  ],
  "request": {
    "message": "\u8bf7\u89c4\u5212\u4e0b\u5b66\u671f",
    "session_id": "31b81f5218794879b820bd8d016cce53"
  },
  "response": [
    200,
    {
      "request_id": "0e14ab2920e24b888b0bd8222a844570",
      "session_id": "31b81f5218794879b820bd8d016cce53",
      "student_id": "workflow-demo",
      "status": "ok",
      "curriculum": {
        "cohort": 2024,
        "major_code": "SIM-CS",
        "program_track": "standard",
        "curriculum_id": "sim-cs-2024",
        "curriculum_version": "sim-v1"
      },
      "coverage": "PENDING",
      "message": "\u89c4\u5212\u6c42\u89e3\u5df2\u8fd0\u884c\uff0c\u6bd5\u4e1a\u5ba1\u6838\u5f85\u6838\u9a8c\u3002",
      "plans": [],
      "issues": [
        {
          "rule_id": "graduation-audit",
          "status": "UNKNOWN",
          "message": "\u7f3a\u5c11\u9002\u7528\u7684\u6bd5\u4e1a\u89c4\u5219\u5ba1\u6838\u670d\u52a1\uff0c\u65e0\u6cd5\u6838\u5b9a\u6bd5\u4e1a\u6761\u4ef6\u3002",
          "code": "AUDIT_UNAVAILABLE",
          "course_codes": [],
          "evidence_level": "UNKNOWN",
          "source_ref": null,
          "curriculum": {
            "cohort": 2024,
            "major_code": "SIM-CS",
            "program_track": "standard",
            "curriculum_id": "sim-cs-2024",
            "curriculum_version": "sim-v1"
          },
          "verified_at": null,
          "unknown_reason": "CREDIT_AUDIT_SERVICE_MISSING"
        }
      ],
      "intent": {
        "intent_type": "PLAN_CREATE",
        "entities": {
          "identity_candidates": [],
          "course_references": []
        },
        "constraints": [],
        "state_delta": [],
        "business_action": null,
        "needs_clarification": false,
        "clarification_question": null,
        "clarification_info": null,
        "source": "mock",
        "prompt_version": "pathpilot-intent-v1.2.0",
        "request_id": "0e14ab2920e24b888b0bd8222a844570",
        "model": null,
        "confidence": null,
        "read_only": false,
        "requires_confirmation": false,
        "error_code": null
      },
      "state_delta": [],
      "profile": null,
      "memory_candidates": [],
      "plan": null,
      "clarification": null,
      "error": null,
      "source": "mock",
      "audit": null,
      "planning": {
        "request_id": "0e14ab2920e24b888b0bd8222a844570",
        "student_id": "workflow-demo",
        "curriculum": {
          "cohort": 2024,
          "major_code": "SIM-CS",
          "program_track": "standard",
          "curriculum_id": "sim-cs-2024",
          "curriculum_version": "sim-v1"
        },
        "plan_version": null,
        "is_simulated": true,
        "plan_candidates": [
          {
            "candidate_id": "0e14ab2920e24b888b0bd8222a844570-PLAN-A",
            "course_codes": [
              "SIM-CS101"
            ],
            "total_credits": 3.0,
            "valid": true,
            "has_unknown": true,
            "unknown_count": 1,
            "hard_issues": [
              {
                "rule_id": "hard-course-exists",
                "status": "PASS",
                "message": "\u5168\u90e8 1 \u95e8\u5019\u9009\u8bfe\u7a0b\u5747\u5b58\u5728\u4e8e\u5f53\u524d\u57f9\u517b\u65b9\u6848 sim-cs-2024 \u76ee\u5f55\u4e2d\u3002",
                "code": "COURSE_EXISTS",
                "course_codes": [
                  "SIM-CS101"
                ],
                "evidence_level": "SOURCE_BACKED",
                "source_ref": "sim-doc:cs-2024#catalog",
                "curriculum": {
                  "cohort": 2024,
                  "major_code": "SIM-CS",
                  "program_track": "standard",
                  "curriculum_id": "sim-cs-2024",
                  "curriculum_version": "sim-v1"
                },
                "verified_at": null,
                "unknown_reason": null
              },
              {
                "rule_id": "hard-already-completed",
                "status": "PASS",
                "message": "\u5019\u9009\u8bfe\u7a0b\u4e2d\u672a\u5305\u542b\u5df2\u4fee\u8bfe\u7a0b\u3002",
                "code": "ALREADY_COMPLETED",
                "course_codes": [
                  "SIM-CS101"
                ],
                "evidence_level": "COMPUTED",
                "source_ref": "completed_courses:workflow-demo",
                "curriculum": {
                  "cohort": 2024,
                  "major_code": "SIM-CS",
                  "program_track": "standard",
                  "curriculum_id": "sim-cs-2024",
                  "curriculum_version": "sim-v1"
                },
                "verified_at": null,
                "unknown_reason": null
              },
              {
                "rule_id": "hard-prerequisite-met",
                "status": "PASS",
                "message": "\u5019\u9009\u8bfe\u7a0b\u5bf9\u5e94\u7684\u5df2\u6838\u5b9e\u5148\u4fee\u89c4\u5219\u5747\u5df2\u6ee1\u8db3\u3002",
                "code": "PREREQUISITE_MET",
                "course_codes": [
                  "SIM-CS101"
                ],
                "evidence_level": "SOURCE_BACKED",
                "source_ref": "sim-doc:cs-2024#prereq",
                "curriculum": {
                  "cohort": 2024,
                  "major_code": "SIM-CS",
                  "program_track": "standard",
                  "curriculum_id": "sim-cs-2024",
                  "curriculum_version": "sim-v1"
                },
                "verified_at": null,
                "unknown_reason": null
              },
              {
                "rule_id": "hard-time-conflict",
                "status": "UNKNOWN",
                "message": "\u8bfe\u7a0b SIM-CS101 \u7f3a\u5c11\u5df2\u6838\u5b9e\u7684\u6559\u5b66\u73ed\u4e0a\u8bfe\u65f6\u95f4\uff0c\u5f53\u524d\u65e0\u6cd5\u5224\u5b9a\u662f\u5426\u5b58\u5728\u6392\u8bfe\u91cd\u53e0\uff08\u672a\u8865\u5168\u4efb\u4f55\u9ed8\u8ba4\u65f6\u95f4\uff09\u3002",
                "code": "TIME_CONFLICT",
                "course_codes": [
                  "SIM-CS101"
                ],
                "evidence_level": "UNKNOWN",
                "source_ref": null,
                "curriculum": {
                  "cohort": 2024,
                  "major_code": "SIM-CS",
                  "program_track": "standard",
                  "curriculum_id": "sim-cs-2024",
                  "curriculum_version": "sim-v1"
                },
                "verified_at": null,
                "unknown_reason": "\u8bfe\u7a0b SIM-CS101 \u7f3a\u5c11\u5df2\u6838\u5b9e\u7684\u6559\u5b66\u73ed\u4e0a\u8bfe\u65f6\u95f4\uff0c\u5f53\u524d\u65e0\u6cd5\u5224\u5b9a\u662f\u5426\u5b58\u5728\u6392\u8bfe\u91cd\u53e0\uff08\u672a\u8865\u5168\u4efb\u4f55\u9ed8\u8ba4\u65f6\u95f4\uff09\u3002"
              }
            ],
            "soft_score": {
              "total": 0.0
            },
            "soft_score_detail": {
              "total_score": 0.0,
              "item_scores": {},
              "neutral_scored_items": {},
              "weights": {},
              "unknown_items": [],
              "unmet_preferences": [],
              "summary": "\u672a\u542f\u7528\u53ef\u8ba1\u5206\u7684\u8f6f\u504f\u597d\u9879\uff0c\u603b\u5206\u4e3a 0.0\u3002",
              "based_on_simulated_schedule": false
            },
            "selected_offerings": {},
            "diff_summary": "\u4ec5\u627e\u5230 1 \u4e2a\u6709\u6548\u5019\u9009\u65b9\u6848\uff0c\u65e0\u65b9\u6848 B \u53ef\u5bf9\u6bd4\u3002",
            "unmet_preferences": [],
            "evidence_refs": [
              "completed_courses:workflow-demo",
              "sim-doc:cs-2024#catalog",
              "sim-doc:cs-2024#prereq"
            ],
            "label": "PLAN-A",
            "is_simulated": true
          }
        ],
        "planning_status": "INSUFFICIENT_CANDIDATES",
        "truncated": false,
        "enumerated_count": 31,
        "infeasibility": null,
        "relaxations": [],
        "scenario_diff": null,
        "errors": [],
        "warnings": [
          "\u4ee5\u4e0b\u8bfe\u7a0b\u7f3a\u5c11\u5df2\u6838\u5b9e\u7684\u6559\u5b66\u73ed\u6216\u4e0a\u8bfe\u65f6\u95f4\uff0c\u65f6\u95f4\u51b2\u7a81\u9879\u5c06\u6807\u8bb0\u4e3a UNKNOWN\uff08\u672a\u8865\u9ed8\u8ba4\u65f6\u95f4\uff09\uff1aSIM-CS101\u3002"
        ]
      }
    }
  ]
}
```

### 3.3 与既有 `artifacts/system-v1/workflow-http.json` 逐项对照

| 对照维度 | `artifacts/system-v1/workflow-http.json` | 本次实跑结果 | 差异结论 |
| --- | --- | --- | --- |
| 5 步 HTTP 状态码序列 | `(200, 401, 201, 403, 200)` | `(200, 401, 201, 403, 200)` | 完全一致 |
| `/health`、`/sessions` 错误体与返回结构 | `contract_version="v3"`, `state_version=0`, `FORBIDDEN` | 完全一致 | 完全一致 |
| `response.curriculum` | `sim-cs-2024` / `sim-v1`（2024, `SIM-CS`, `standard`） | 完全一致 | 完全一致 |
| `response.intent` | `PLAN_CREATE`, `source="mock"`, `prompt_version="pathpilot-intent-v1.2.0"` | 完全一致 | 完全一致 |
| `response.audit` & `response.issues[0]` | `audit=null`, `code="AUDIT_UNAVAILABLE"`, `status="UNKNOWN"`, `unknown_reason="CREDIT_AUDIT_SERVICE_MISSING"` | 完全一致 | 完全一致 |
| `response.planning` 核心指标 | `planning_status="INSUFFICIENT_CANDIDATES"`, `is_simulated=true`, `plan_version=null`, `enumerated_count=31`, `truncated=false`, 候选 `PLAN-A=["SIM-CS101"]` (`total_credits=3.0`, `valid=true`, `has_unknown=true`, `unknown_count=1`, `TIME_CONFLICT=UNKNOWN`) | 完全一致 | 完全一致 |
| 唯一变化字段 | `session_id="4c73d9e5..."`, `request_id="9acdf3bf..." / "a83e844a..."` | `session_id="31b81f52..."`, `request_id="6aa32bde..." / "0e14ab29..."` | 仅随机 UUID 不同，业务输出零差异 |

**实跑观察**：当前 `business_http.py` 入口将 `synthetic_catalog=demo_catalog()` 硬编码传入 `planning_workflow`，且 `MockTable` 仅包含 `"请规划下学期"` 和 `"查学分"` 两条语句；因此 HTTP 入口当前演示的是**合成课表上的真实求解**，真实暂存目录与多轮/记忆路径需通过编排器 `AgentOrchestrator + planning_workflow`（不传 `synthetic_catalog`）进行联调取证（见第 4 节）。

---

## 4. F/G 逐项真实联调取证

以下 5 项取证均运行在 `8fbd768` 的真实集成工作流路径（`AgentOrchestrator.turn -> planning_workflow -> planning.solver.solve -> planning.adapter.planning_payload`，及 D05 持久化仓储/契约校验层）上，未绕过工作流直接伪造结果。

### 4.1 D.1 暂存目录参与求解（英语学院 Phase 1 真实数据）

#### 做法

1. 将从 `origin/data/uibe-curriculum-2024-2025` 提取的 2 份英语学院源 PDF 放入临时源目录，调用 `backend.app.db.importer.import_bundle(db, "data/course_prereq.sample.json", source_root, apply=True)` 写入临时 SQLite `curriculum_import_stage` 表；重开数据库连接复导确认幂等（`["staged"]*6` -> `["unchanged"]*6`），通过 `StagedCurriculumRepository` 读回 6 条培养方案共 **641 门课程、34 条明确先修、607 门未提及先修**。
2. 选取 `2024 级英语专业`（`CurriculumKey(cohort=2024, major_code="050201", program_track="none", curriculum_id="uibe-2024-050201-none", curriculum_version="1")`，102 门课、6 条明确先修、96 门未提及、`coverage="PARTIAL"`）注册至 `curricula` 并绑定学生与会话，**不传 `synthetic_catalog`**，直接以 `planning=planning_workflow` 经 `AgentOrchestrator.turn()` 发送 `"请规划下学期"`：
   - **实跑 1A（无已修课）**：验证真实暂存目录 102 门课直接进入 `planning_workflow` 与 `solve`，候选课程全部回查 `StagedCurriculumRepository` 证实来自真实目录及 PDF 页码。
   - **实跑 1B（已修 `ENG183`）**：该方案明确先修规则 `prereq-2024-ENG184` 要求 `ENG184` 先修 `ENG183`（证据：`2024/07_英语学院本科培养方案.pdf#page=6`）。通过 `CourseRecordRepository` 写入 `ENG183` `PASSED` 记录后，走**完全未修改的** `AgentOrchestrator.turn -> planning_workflow -> solve -> planning_payload`，观察候选是否自动选中 `ENG184` 并在 `PlanningResultPayload` 的 `hard_issues` 与 `evidence_refs` 中直接携带真实 PDF 页码 `source_ref`。

#### 暂存回读汇总（原文）

```json
{
  "first_results": [
    "staged",
    "staged",
    "staged",
    "staged",
    "staged",
    "staged"
  ],
  "repeat_results": [
    "unchanged",
    "unchanged",
    "unchanged",
    "unchanged",
    "unchanged",
    "unchanged"
  ],
  "total_curricula": 6,
  "total_courses": 641,
  "total_explicit_prereqs": 34,
  "total_unmentioned_prereqs": 607,
  "curricula_summary": [
    {
      "key": {
        "cohort": 2024,
        "major_code": "050201",
        "program_track": "none",
        "curriculum_id": "uibe-2024-050201-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 102,
      "explicit_prereq_count": 6,
      "unmentioned_prereq_count": 96
    },
    {
      "key": {
        "cohort": 2024,
        "major_code": "050261",
        "program_track": "none",
        "curriculum_id": "uibe-2024-050261-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 99,
      "explicit_prereq_count": 6,
      "unmentioned_prereq_count": 93
    },
    {
      "key": {
        "cohort": 2024,
        "major_code": "050262",
        "program_track": "none",
        "curriculum_id": "uibe-2024-050262-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 154,
      "explicit_prereq_count": 5,
      "unmentioned_prereq_count": 149
    },
    {
      "key": {
        "cohort": 2025,
        "major_code": "050201",
        "program_track": "none",
        "curriculum_id": "uibe-2025-050201-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 98,
      "explicit_prereq_count": 6,
      "unmentioned_prereq_count": 92
    },
    {
      "key": {
        "cohort": 2025,
        "major_code": "050261",
        "program_track": "none",
        "curriculum_id": "uibe-2025-050261-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 96,
      "explicit_prereq_count": 6,
      "unmentioned_prereq_count": 90
    },
    {
      "key": {
        "cohort": 2025,
        "major_code": "050262",
        "program_track": "none",
        "curriculum_id": "uibe-2025-050262-none",
        "curriculum_version": "1"
      },
      "coverage": "PARTIAL",
      "course_count": 92,
      "explicit_prereq_count": 5,
      "unmentioned_prereq_count": 87
    }
  ],
  "eng_2024_explicit_prereqs": [
    {
      "rule_id": "prereq-2024-ENG184",
      "course_code": "ENG184",
      "required_courses": [
        "ENG183"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=6"
    },
    {
      "rule_id": "prereq-2024-ENG185",
      "course_code": "ENG185",
      "required_courses": [
        "ENG183",
        "ENG184"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=6"
    },
    {
      "rule_id": "prereq-2024-ENG186",
      "course_code": "ENG186",
      "required_courses": [
        "ENG183",
        "ENG184",
        "ENG185"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=13"
    },
    {
      "rule_id": "prereq-2024-ENG628",
      "course_code": "ENG628",
      "required_courses": [
        "ENG819"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=19"
    },
    {
      "rule_id": "prereq-2024-ENG778",
      "course_code": "ENG778",
      "required_courses": [
        "ENG775"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=6"
    },
    {
      "rule_id": "prereq-2024-ENG781",
      "course_code": "ENG781",
      "required_courses": [
        "ENG775",
        "ENG778"
      ],
      "evidence_state": "VERIFIED",
      "source_ref": "2024/07_英语学院本科培养方案.pdf#page=7"
    }
  ]
}
```

#### 实跑 1A（无已修课）请求、结果摘要与真实目录回查（原文）

请求：

```json
{
  "trusted_student_id": "stu-eng-2024",
  "session_id": "sess-eng-1",
  "message": "请规划下学期",
  "expected_state_version": 0
}
```

实跑 1A 返回 `status="ok"`、`request_id="abe411affce9413a8242d9f04e011e5d"`、`planning_status="OK"`、`truncated=true`、`enumerated_count=20000`，选出 `PLAN-A=["ENG183", "ESP320", "ESP321"]`（12.0 学分、`has_unknown=true`、`unknown_count=3`）与 `PLAN-B=["ENG183", "ESP320", "ESP322"]`（12.0 学分）；因 3 门课先修均为 `UNMENTIONED` 且目录 `coverage="PARTIAL"`，`evidence_refs=["catalog:uibe-2024-050201-none:PARTIAL", "completed_courses:stu-eng-2024"]`。候选课程与 `StagedCurriculumRepository` 真实目录回查对照（原文）：

```json
[
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-A",
    "course_code": "ENG183",
    "course_name": "综合商务英语（一）",
    "credits": 6.0,
    "category": "学科基础",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=6",
    "catalog_verification": "verified"
  },
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-A",
    "course_code": "ESP320",
    "course_name": "第二外语（西）（一）",
    "credits": 3.0,
    "category": "学科基础",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=6",
    "catalog_verification": "verified"
  },
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-A",
    "course_code": "ESP321",
    "course_name": "第二外语（西）（二）",
    "credits": 3.0,
    "category": "学科基础",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=16",
    "catalog_verification": "verified"
  },
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-B",
    "course_code": "ENG183",
    "course_name": "综合商务英语（一）",
    "credits": 6.0,
    "category": "学科基础",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=6",
    "catalog_verification": "verified"
  },
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-B",
    "course_code": "ESP320",
    "course_name": "第二外语（西）（一）",
    "credits": 3.0,
    "category": "学科基础",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=6",
    "catalog_verification": "verified"
  },
  {
    "candidate_id": "abe411affce9413a8242d9f04e011e5d-PLAN-B",
    "course_code": "ESP322",
    "course_name": "第二外语（西）（三）",
    "credits": 3.0,
    "category": "1 门课程）",
    "catalog_source_ref": "2024/07_英语学院本科培养方案.pdf#page=18",
    "catalog_verification": "verified"
  }
]
```

#### 实跑 1B（已修 `ENG183`）走未修改 `AgentOrchestrator.turn -> planning_workflow` 完整请求与响应（原文）

请求：

```json
{"trusted_student_id": "stu-eng-prereq", "session_id": "sess-eng-prereq-2", "message": "请规划下学期", "expected_state_version": 0}
```

完整 `ChatTurnResponse` JSON（紧凑无损原文）：

```json
{"request_id":"39049fbef489417385e5e4083c989097","session_id":"sess-eng-prereq-2","student_id":"stu-eng-prereq","status":"ok","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"coverage":"PENDING","message":"规划求解已运行，毕业审核待核验。","plans":[],"issues":[{"rule_id":"graduation-audit","status":"UNKNOWN","message":"缺少适用的毕业规则审核服务，无法核定毕业条件。","code":"AUDIT_UNAVAILABLE","course_codes":[],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"CREDIT_AUDIT_SERVICE_MISSING"}],"intent":{"intent_type":"PLAN_CREATE","entities":{"identity_candidates":[],"course_references":[]},"constraints":[],"state_delta":[],"business_action":null,"needs_clarification":false,"clarification_question":null,"clarification_info":null,"source":"mock","prompt_version":"pathpilot-intent-v1.2.0","request_id":"39049fbef489417385e5e4083c989097","model":null,"confidence":null,"read_only":false,"requires_confirmation":false,"error_code":null},"state_delta":[],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock","audit":null,"planning":{"request_id":"39049fbef489417385e5e4083c989097","student_id":"stu-eng-prereq","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"plan_version":null,"is_simulated":true,"plan_candidates":[{"candidate_id":"39049fbef489417385e5e4083c989097-PLAN-A","course_codes":["ENG184","ESP320","ESP321"],"total_credits":12.0,"valid":true,"has_unknown":true,"unknown_count":3,"hard_issues":[{"rule_id":"hard-course-exists","status":"UNKNOWN","message":"培养方案 uibe-2024-050201-none 的课程目录处于 PARTIAL 状态（尚未完全核实），无法将课程存在性判定为已通过。","code":"COURSE_EXISTS","course_codes":["ENG184","ESP320","ESP321"],"evidence_level":"UNKNOWN","source_ref":"catalog:uibe-2024-050201-none:PARTIAL","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"培养方案 uibe-2024-050201-none 的课程目录处于 PARTIAL 状态（尚未完全核实），无法将课程存在性判定为已通过。"},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["ENG184","ESP320","ESP321"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-eng-prereq","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"UNKNOWN","message":"部分先修条件无法判定（不可视为已通过）：ESP320 缺少先修规则数据; ESP321 缺少先修规则数据。","code":"PREREQUISITE_MET","course_codes":["ESP320","ESP321"],"evidence_level":"UNKNOWN","source_ref":"2024/07_英语学院本科培养方案.pdf#page=6","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"部分先修条件无法判定（不可视为已通过）：ESP320 缺少先修规则数据; ESP321 缺少先修规则数据。"},{"rule_id":"hard-time-conflict","status":"UNKNOWN","message":"课程 ENG184, ESP320, ESP321 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。","code":"TIME_CONFLICT","course_codes":["ENG184","ESP320","ESP321"],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"课程 ENG184, ESP320, ESP321 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。"}],"soft_score":{"total":0.0},"soft_score_detail":{"total_score":0.0,"item_scores":{},"neutral_scored_items":{},"weights":{},"unknown_items":[],"unmet_preferences":[],"summary":"未启用可计分的软偏好项，总分为 0.0。","based_on_simulated_schedule":false},"selected_offerings":{},"diff_summary":"方案 B 相比方案 A：多了 ESP322，少了 ESP321。","unmet_preferences":[],"evidence_refs":["2024/07_英语学院本科培养方案.pdf#page=6","catalog:uibe-2024-050201-none:PARTIAL","completed_courses:stu-eng-prereq"],"label":"PLAN-A","is_simulated":true},{"candidate_id":"39049fbef489417385e5e4083c989097-PLAN-B","course_codes":["ENG184","ESP320","ESP322"],"total_credits":12.0,"valid":true,"has_unknown":true,"unknown_count":3,"hard_issues":[{"rule_id":"hard-course-exists","status":"UNKNOWN","message":"培养方案 uibe-2024-050201-none 的课程目录处于 PARTIAL 状态（尚未完全核实），无法将课程存在性判定为已通过。","code":"COURSE_EXISTS","course_codes":["ENG184","ESP320","ESP322"],"evidence_level":"UNKNOWN","source_ref":"catalog:uibe-2024-050201-none:PARTIAL","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"培养方案 uibe-2024-050201-none 的课程目录处于 PARTIAL 状态（尚未完全核实），无法将课程存在性判定为已通过。"},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["ENG184","ESP320","ESP322"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-eng-prereq","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"UNKNOWN","message":"部分先修条件无法判定（不可视为已通过）：ESP320 缺少先修规则数据; ESP322 缺少先修规则数据。","code":"PREREQUISITE_MET","course_codes":["ESP320","ESP322"],"evidence_level":"UNKNOWN","source_ref":"2024/07_英语学院本科培养方案.pdf#page=6","curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"部分先修条件无法判定（不可视为已通过）：ESP320 缺少先修规则数据; ESP322 缺少先修规则数据。"},{"rule_id":"hard-time-conflict","status":"UNKNOWN","message":"课程 ENG184, ESP320, ESP322 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。","code":"TIME_CONFLICT","course_codes":["ENG184","ESP320","ESP322"],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2024,"major_code":"050201","program_track":"none","curriculum_id":"uibe-2024-050201-none","curriculum_version":"1"},"verified_at":null,"unknown_reason":"课程 ENG184, ESP320, ESP322 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。"}],"soft_score":{"total":0.0},"soft_score_detail":{"total_score":0.0,"item_scores":{},"neutral_scored_items":{},"weights":{},"unknown_items":[],"unmet_preferences":[],"summary":"未启用可计分的软偏好项，总分为 0.0。","based_on_simulated_schedule":false},"selected_offerings":{},"diff_summary":"方案 B 相比方案 A：多了 ESP322，少了 ESP321。","unmet_preferences":[],"evidence_refs":["2024/07_英语学院本科培养方案.pdf#page=6","catalog:uibe-2024-050201-none:PARTIAL","completed_courses:stu-eng-prereq"],"label":"PLAN-B","is_simulated":true}],"planning_status":"OK","truncated":true,"enumerated_count":20000,"infeasibility":null,"relaxations":[],"scenario_diff":null,"errors":[],"warnings":["待选课程中包含已通过课程，已从待选列表中剔除：ENG183。","以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）：CLL402, ENG184, ENG185, ENG186, ENG187, ENG188, ENG194, ENG263, ENG299, ENG301, ENG323, ENG356, ENG357, ENG359, ENG360, ENG361, ENG366, ENG450, ENG463, ENG465, ENG470, ENG484, ENG487, ENG491, ENG493, ENG495, ENG519, ENG526, ENG531, ENG540, ENG549, ENG598, ENG599, ENG628, ENG631, ENG633, ENG645, ENG648, ENG733, ENG734, ENG740, ENG742, ENG765, ENG766, ENG772, ENG773, ENG775, ENG777, ENG778, ENG779, ENG780, ENG781, ENG782, ENG783, ENG784, ENG786, ENG787, ENG792, ENG794, ENG795, ENG796, ENG797, ENG798, ENG799, ENG800, ENG807, ENG808, ENG809, ENG810, ENG811, ENG812, ENG813, ENG814, ENG815, ENG817, ENG818, ENG819, ENG820, ENG821, ENG822, ENG823, ENG824, ENG827, ENG831, ENG833, ENG834, ENG836, ENG837, ENG838, ENG839, ENG845, ENG846, ENG847, ENG850, ENT307, ESP320, ESP321, ESP322, ESP323, GER348, HUM428。","组合总数超过上限（20000），已停止枚举，实际枚举了 20000 个组合。"]}}
```

#### 结论（已取证）

- **已通过真实工作流取证**：`planning_workflow`（L22-34）在未传 `synthetic_catalog` 时，直接从 `StagedCurriculumRepository(db).payload(key)` 与 `repo.prerequisites(key)` 构造 `CurriculumContext` 并执行 `solve` + `planning_payload`。
- **候选来自真实目录且先修证据指向真实 PDF 页码**：
  - 实跑 1A 选出 `PLAN-A=["ENG183", "ESP320", "ESP321"]`、`PLAN-B=["ENG183", "ESP320", "ESP322"]`，全部来自 2024 级英语专业 102 门真实暂存目录（`ENG183` 综合商务英语（一）P6、`ESP320` 第二外语（西）（一）P6、`ESP321` P16、`ESP322` P18）。
  - 实跑 1B（已修 `ENG183`）自动剔除已通过的 `ENG183` 并选出 `PLAN-A=["ENG184", "ESP320", "ESP321"]`、`PLAN-B=["ENG184", "ESP320", "ESP322"]`，**在未修改的真实工作流响应中直接输出 `hard_issues[2].source_ref = "2024/07_英语学院本科培养方案.pdf#page=6"` 且 `evidence_refs` 包含 `"2024/07_英语学院本科培养方案.pdf#page=6"`**（`ENG184` 满足已核实先修规则 `prereq-2024-ENG184`）。
- **同时发现 3 条客观现状/边界观察**：
  1. 因英语学院 Phase 1 目录整体 `coverage="PARTIAL"`，`planning/hard_rules.py`（L194-214）对 `COURSE_EXISTS` 返回 `UNKNOWN` 且 `source_ref="catalog:uibe-2024-050201-none:PARTIAL"`（未透传单课 PDF 页码，仅在目录为 `VERIFIED` 时输出单课 PDF 页码）；同时缺真实教学班时间，`TIME_CONFLICT` 诚实标为 `UNKNOWN`，`truncated=true`（102 门全量枚举达到 20,000 上限截断）。
  2. `business_http.py` 当前固定传入 `synthetic_catalog=demo_catalog()`，尚未在 HTTP 层开放按学生绑定方案走 `StagedCurriculumRepository`（归组员 3）。
  3. 真实暂存数据回查中发现 1 处提取噪声：`uibe-2024-050201-none` 中 `ESP322`（第二外语（西）（三））的 `category` 字段为 `"1 门课程）"`（来自 `data/course_prereq.sample.json` 原提取文本，记录供组员 2 后续清洗参考）。

---

### 4.2 D.2 长期记忆 → 软约束评分排序

#### 代码接线审查结果

通读代码确认：**长期记忆到 `SoftPreferences` 的映射在后端编排层已部分接线**，链路为：
1. `ChatContextBuilder.build()`（`backend/app/chat_context.py:65-79`）调用 `MemoryService(db).effective_preferences(context)` -> `MemoryRepository.confirmed_for_scope`（要求 `status='confirmed' AND simulated=0`）-> `is_effective`（`backend/app/memory/scope.py:4-11`，要求 `source != 'mock' and not simulated`）-> `preference(memory.content)`（`backend/app/memory/preferences.py:7-22`），将已确认长期偏好注入 `context.effective_state`（`scope="long_term"`）。
2. `planning_workflow()`（`backend/app/planning_workflow.py:36-49`）提取 `context.effective_state` 中 `scope == "long_term"` 条目，将 `avoid_early_class` 映射到 `SoftPreferences.avoid_early_morning`，将 `avoid_friday` 映射到 `SoftPreferences.prefer_free_friday`。

#### 做法

构造三组真实工作流对照实验：
- **实验 2A（Mock 记忆授权拦截验证）**：通过 `MockIntentGateway` 发送 `"以后都想避开早八"` 产生 `pending` 候选（`source="mock", simulated=1`），随后走 `AgentOrchestrator.turn` 尝试 `CONFIRM_MEMORY`，复核是否被拦截。
- **实验 2B（信任长期记忆 D05 全生命周期确认 → 跨会话召回 → 改变软评分与排序）**：选用仓库自带带真实节次时间差异的夹具 `planning/fixtures/plan_2025_ds.json`（`SIM-DS101` 已修；`SIM-DS201` 上课时间为周三第 1-2 节**早八**，`SIM-DS202` 为周五第 3-4 节非早八，`SIM-DS301` 无排课）。
  1. **确认前（会话 `sess-ds-1`, `state_version=0`）**：发送 `"请规划下学期"` 抓基线响应 JSON；
  2. **D05 授权确认**：按 `tests/test_d05_memory_lifecycle.py` 口径写入待确认信任记录 `pref-early-1`（`source="user", simulated=0, status="pending", content={"key":"avoid_early_class","params":{"value":true}}`），经 `AgentOrchestrator.turn` 发送 `"确认偏好pref-early-1"` 获取服务端签发 token，再发送 `"确认 <token>"` 完成事务确认（`status="confirmed"`, `state_version` 升至 `1`）；
  3. **确认后跨会话（新会话 `sess-ds-2`, `state_version=1`）**：发送 `"请规划下学期"`，抓前后对照 JSON，验证 `soft_score`、`soft_score_detail` 与 `PLAN-A` / `PLAN-B` 排序改变。
- **实验 2C（真实英语学院暂存目录 + 已确认长期偏好）**：对 2024 级英语专业暂存目录在确认 `avoid_early_class=True` 前后各跑一次 `AgentOrchestrator.turn -> planning_workflow`，验证无排课表时偏好仍送达求解器并按中性分 50.0 计入 `unknown_items`。

#### 实验 2A：Mock 候选授权被拒原文

```json
{
  "candidate_persisted": {
    "student_id": "stu-ds-2025",
    "memory_id": "9c765829-5a03-59ba-ad0e-9c0bea84a76d",
    "curriculum_fk": null,
    "category": "long_term",
    "status": "pending",
    "source": "mock",
    "content": "{\"action\": \"add\", \"key\": \"avoid_early_class\", \"params\": {}, \"scope\": \"long_term\", \"source_text\": null}",
    "created_at": "2026-12-08T06:28:40.980979+00:00",
    "simulated": 1,
    "revision": 0
  },
  "confirm_attempt_error": "ScopeError: Memory is unavailable in the current scope"
}
```

#### 实验 2B：长期偏好确认前后对照（完整请求/响应 JSON 原文）

**确认前请求与响应（`sess-ds-1`, `state_version=0`，紧凑无损原文）**：

```json
{"before_request":{"trusted_student_id":"stu-ds-2025","session_id":"sess-ds-1","message":"请规划下学期","expected_state_version":0},"before_response":{"request_id":"e84a088d594743738235e6bb4b2183f5","session_id":"sess-ds-1","student_id":"stu-ds-2025","status":"ok","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"coverage":"PENDING","message":"规划求解已运行，毕业审核待核验。","plans":[],"issues":[{"rule_id":"graduation-audit","status":"UNKNOWN","message":"缺少适用的毕业规则审核服务，无法核定毕业条件。","code":"AUDIT_UNAVAILABLE","course_codes":[],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"CREDIT_AUDIT_SERVICE_MISSING"}],"intent":{"intent_type":"PLAN_CREATE","entities":{"identity_candidates":[],"course_references":[]},"constraints":[],"state_delta":[],"business_action":null,"needs_clarification":false,"clarification_question":null,"clarification_info":null,"source":"mock","prompt_version":"pathpilot-intent-v1.2.0","request_id":"e84a088d594743738235e6bb4b2183f5","model":null,"confidence":null,"read_only":false,"requires_confirmation":false,"error_code":null},"state_delta":[],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock","audit":null,"planning":{"request_id":"e84a088d594743738235e6bb4b2183f5","student_id":"stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"plan_version":null,"is_simulated":true,"plan_candidates":[{"candidate_id":"e84a088d594743738235e6bb4b2183f5-PLAN-A","course_codes":["SIM-DS201","SIM-DS202","SIM-DS301"],"total_credits":9.0,"valid":true,"has_unknown":true,"unknown_count":2,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 3 门候选课程均存在于当前培养方案 sim-ds-2025 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-DS201","SIM-DS202","SIM-DS301"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#catalog","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-DS201","SIM-DS202","SIM-DS301"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"UNKNOWN","message":"部分先修条件无法判定（不可视为已通过）：SIM-DS301 缺少先修规则数据。","code":"PREREQUISITE_MET","course_codes":["SIM-DS301"],"evidence_level":"UNKNOWN","source_ref":"sim-doc:ds-2025#prereq","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"部分先修条件无法判定（不可视为已通过）：SIM-DS301 缺少先修规则数据。"},{"rule_id":"hard-time-conflict","status":"UNKNOWN","message":"课程 SIM-DS301 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。","code":"TIME_CONFLICT","course_codes":["SIM-DS301"],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"课程 SIM-DS301 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。"}],"soft_score":{"total":0.0},"soft_score_detail":{"total_score":0.0,"item_scores":{},"neutral_scored_items":{},"weights":{},"unknown_items":[],"unmet_preferences":[],"summary":"未启用可计分的软偏好项，总分为 0.0。","based_on_simulated_schedule":false},"selected_offerings":{"SIM-DS201":"SIM-OFF-DS201-01","SIM-DS202":"SIM-OFF-DS202-01"},"diff_summary":"方案 B 相比方案 A：少了 SIM-DS301。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-ds-2025","sim-doc:ds-2025#catalog","sim-doc:ds-2025#prereq"],"label":"PLAN-A","is_simulated":true},{"candidate_id":"e84a088d594743738235e6bb4b2183f5-PLAN-B","course_codes":["SIM-DS201","SIM-DS202"],"total_credits":7.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 2 门候选课程均存在于当前培养方案 sim-ds-2025 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#catalog","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#prereq","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":0.0},"soft_score_detail":{"total_score":0.0,"item_scores":{},"neutral_scored_items":{},"weights":{},"unknown_items":[],"unmet_preferences":[],"summary":"未启用可计分的软偏好项，总分为 0.0。","based_on_simulated_schedule":false},"selected_offerings":{"SIM-DS201":"SIM-OFF-DS201-01","SIM-DS202":"SIM-OFF-DS202-01"},"diff_summary":"方案 B 相比方案 A：少了 SIM-DS301。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-ds-2025","sim-doc:ds-2025#catalog","sim-doc:ds-2025#prereq","sim-schedule:ds-2025"],"label":"PLAN-B","is_simulated":true}],"planning_status":"OK","truncated":false,"enumerated_count":7,"infeasibility":null,"relaxations":[],"scenario_diff":null,"errors":[],"warnings":["待选课程中包含已通过课程，已从待选列表中剔除：SIM-DS101。","以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）：SIM-DS301。"]}}}
```

**D05 提案确认、落库状态与新会话 `sess-ds-2` 召回上下文**：

```json
{
  "propose_message": "请回复「确认 4289d0f1481641b4868e7e5fc35a9229」授权本次记忆操作。",
  "confirm_response": {
    "request_id": "23b1efcb6f3c4bfcbe90645c3ded310e",
    "session_id": "sess-ds-1",
    "student_id": "stu-ds-2025",
    "status": "ok",
    "curriculum": {
      "cohort": 2025,
      "major_code": "SIM-DS",
      "program_track": "honors",
      "curriculum_id": "sim-ds-2025",
      "curriculum_version": "sim-v1"
    },
    "coverage": "PENDING",
    "message": "记忆已确认。",
    "plans": [],
    "issues": [],
    "intent": null,
    "state_delta": [],
    "profile": null,
    "memory_candidates": [],
    "plan": null,
    "clarification": null,
    "error": null,
    "source": "system",
    "audit": null,
    "planning": null
  },
  "confirmed_memory_row": {
    "student_id": "stu-ds-2025",
    "memory_id": "pref-early-1",
    "curriculum_fk": null,
    "category": "long_term",
    "status": "confirmed",
    "source": "user",
    "content": "{\"key\": \"avoid_early_class\", \"params\": {\"value\": true}}",
    "created_at": "2026-12-08T00:00:00+00:00",
    "simulated": 0,
    "revision": 1
  },
  "recalled_effective_state": [
    {
      "key": "avoid_early_class",
      "action": "add",
      "params": {
        "value": true
      },
      "scope": "long_term",
      "source_text": null,
      "original_scope": null
    }
  ]
}
```

**确认后跨会话请求与响应（`sess-ds-2`, `state_version=1`，紧凑无损原文）**：

```json
{"after_request":{"trusted_student_id":"stu-ds-2025","session_id":"sess-ds-2","message":"请规划下学期","expected_state_version":1},"after_response":{"request_id":"815e8fd50f1f4b7ea59397006d65ad4a","session_id":"sess-ds-2","student_id":"stu-ds-2025","status":"ok","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"coverage":"PENDING","message":"规划求解已运行，毕业审核待核验。","plans":[],"issues":[{"rule_id":"graduation-audit","status":"UNKNOWN","message":"缺少适用的毕业规则审核服务，无法核定毕业条件。","code":"AUDIT_UNAVAILABLE","course_codes":[],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"CREDIT_AUDIT_SERVICE_MISSING"}],"intent":{"intent_type":"PLAN_CREATE","entities":{"identity_candidates":[],"course_references":[]},"constraints":[],"state_delta":[],"business_action":null,"needs_clarification":false,"clarification_question":null,"clarification_info":null,"source":"mock","prompt_version":"pathpilot-intent-v1.2.0","request_id":"815e8fd50f1f4b7ea59397006d65ad4a","model":null,"confidence":null,"read_only":false,"requires_confirmation":false,"error_code":null},"state_delta":[],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock","audit":null,"planning":{"request_id":"815e8fd50f1f4b7ea59397006d65ad4a","student_id":"stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"plan_version":null,"is_simulated":true,"plan_candidates":[{"candidate_id":"815e8fd50f1f4b7ea59397006d65ad4a-PLAN-A","course_codes":["SIM-DS202"],"total_credits":4.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 1 门候选课程均存在于当前培养方案 sim-ds-2025 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#catalog","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-DS202"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#prereq","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":100.0,"AVOID_EARLY_MORNING":100.0},"soft_score_detail":{"total_score":100.0,"item_scores":{"AVOID_EARLY_MORNING":100.0},"neutral_scored_items":{},"weights":{"AVOID_EARLY_MORNING":1.0},"unknown_items":[],"unmet_preferences":[],"summary":"避开早八 100.0 分（模拟/已核实课表未落入第 1-2 节）；注：时间偏好得分建立在模拟排课数据上","based_on_simulated_schedule":true},"selected_offerings":{"SIM-DS202":"SIM-OFF-DS202-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-DS201。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-ds-2025","sim-doc:ds-2025#catalog","sim-doc:ds-2025#prereq","sim-schedule:ds-2025"],"label":"PLAN-A","is_simulated":true},{"candidate_id":"815e8fd50f1f4b7ea59397006d65ad4a-PLAN-B","course_codes":["SIM-DS201","SIM-DS202"],"total_credits":7.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 2 门候选课程均存在于当前培养方案 sim-ds-2025 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#catalog","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:ds-2025#prereq","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-DS201","SIM-DS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:ds-2025","curriculum":{"cohort":2025,"major_code":"SIM-DS","program_track":"honors","curriculum_id":"sim-ds-2025","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":50.0,"AVOID_EARLY_MORNING":50.0},"soft_score_detail":{"total_score":50.0,"item_scores":{"AVOID_EARLY_MORNING":50.0},"neutral_scored_items":{},"weights":{"AVOID_EARLY_MORNING":1.0},"unknown_items":[],"unmet_preferences":["包含 2 节早八课程（第 1-2 节）"],"summary":"避开早八 50.0 分（含 2 节早八）；注：时间偏好得分建立在模拟排课数据上","based_on_simulated_schedule":true},"selected_offerings":{"SIM-DS201":"SIM-OFF-DS201-01","SIM-DS202":"SIM-OFF-DS202-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-DS201。","unmet_preferences":["包含 2 节早八课程（第 1-2 节）"],"evidence_refs":["completed_courses:stu-ds-2025","sim-doc:ds-2025#catalog","sim-doc:ds-2025#prereq","sim-schedule:ds-2025"],"label":"PLAN-B","is_simulated":true}],"planning_status":"OK","truncated":false,"enumerated_count":7,"infeasibility":null,"relaxations":[],"scenario_diff":null,"errors":[],"warnings":["待选课程中包含已通过课程，已从待选列表中剔除：SIM-DS101。","以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）：SIM-DS301。"]}}}
```

#### 实验 2C：真实暂存英语学院目录确认前后 `soft_score_detail` 对照（原文）

```json
{
  "before_soft_score_detail": {
    "total_score": 0.0,
    "item_scores": {},
    "neutral_scored_items": {},
    "weights": {},
    "unknown_items": [],
    "unmet_preferences": [],
    "summary": "未启用可计分的软偏好项，总分为 0.0。",
    "based_on_simulated_schedule": false
  },
  "after_soft_score_detail": {
    "total_score": 50.0,
    "item_scores": {},
    "neutral_scored_items": {
      "AVOID_EARLY_MORNING": 50.0
    },
    "weights": {
      "AVOID_EARLY_MORNING": 1.0
    },
    "unknown_items": [
      "AVOID_EARLY_MORNING"
    ],
    "unmet_preferences": [],
    "summary": "有 1 项偏好（AVOID_EARLY_MORNING）因缺少已核实的上课时间无法判断，已按中性分 50.0 计入（待核实）",
    "based_on_simulated_schedule": false
  }
}
```

#### 结论（已接线并实证评分/排序改变；同时登记 2 处精确缺口）

- **已实证生效**：信任记录（`source="user", simulated=0`）经 D05 授权确认并在**新会话**跨会话召回后，成功进入 `planning_workflow -> SoftPreferences(avoid_early_morning=True)`：
  - `plan_2025_ds.json` 上，`PLAN-A` 从 `["SIM-DS201", "SIM-DS202", "SIM-DS301"]`（`soft_score.total=0.0`）切换为无早八的 `["SIM-DS202"]`（`soft_score.total=100.0, AVOID_EARLY_MORNING=100.0`），而包含早八课 `SIM-DS201` 的 `["SIM-DS201", "SIM-DS202"]` 降至 `PLAN-B`（`soft_score.total=50.0`，`unmet_preferences=["包含 2 节早八课程（第 1-2 节）"]`）。
  - 真实英语学院暂存目录上（无教学班时间），确认后 `soft_score_detail` 从 `total_score=0.0, unknown_items=[]` 变为 `total_score=50.0, neutral_scored_items={"AVOID_EARLY_MORNING": 50.0}, unknown_items=["AVOID_EARLY_MORNING"]`，证明偏好送达求解器且未虚构排课时间。
- **精确缺口登记**：
  1. **Mock / simulated 记忆闭环受阻（归组员 3）**：`MockIntentGateway` 产出的长期记忆候选落库为 `source="mock", simulated=1`，被 `MemoryLifecycle._target`（`backend/app/memory/lifecycle.py:27-28`）、`MemoryRepository.confirmed_for_scope`（`backend/app/db/repository.py:143`）、`is_effective`（`backend/app/memory/scope.py:9`）以及 SQLite CHECK 约束（`db/demo_migrations/002_demo_persistence.sql:77`）四处一致拦截（报 `ScopeError: Memory is unavailable in the current scope`）。与 `docs/member3/D06-acceptance.md` L10 结论完全吻合。
  2. **软偏好字段映射不全且未接 HTTP 路由（归组员 3）**：`backend/app/planning_workflow.py`（L36-49）仅映射 `avoid_early_class` 与 `avoid_friday` 两个长期偏好键，未映射其余 `ConstraintKey`（如长期 `target_credits`、`free_weekday_afternoon`、`balanced_course_load`、`include_course`、`exclude_course`）以及 `SoftPreferences.preferred_course_groups`；同时 `business_http.py` 未接入记忆确认/删除流程。

---

### 4.3 D.3 多轮修改学分约束重求解

#### 代码审查与实跑做法

检查全链路对"学分修改"的接线情况，发现**目标学分（软偏好 `goal.target_credits`）**与**硬性学分上下限（`constraints.credit_bounds` -> `HardConstraints.min_credits/max_credits`）**处于完全不同的接线状态，故分两组实跑取证：

- **实验 3A（软目标 `goal.target_credits` — 已接线路径）**：在 `plan_2024_cs.json`（已修 `SIM-CS101`，有效组合学分涵盖 3/4/6/7 学分）同一会话 `sess-multi-1` 中，经 `MockIntentGateway -> AgentOrchestrator.turn -> planning_workflow` 连续执行两轮 `UPDATE_GOAL`（投影为 `PLAN_UPDATE`）：
  - 第 1 轮（`expected_state_version=0`）：`"本学期目标学分设为3学分"`（`StateDelta: ADD goal.target_credits = 3`）；
  - 第 2 轮（`expected_state_version=1`）：`"把目标学分改成7学分"`（`StateDelta: UPDATE goal.target_credits = 7`）。
- **实验 3B（硬性学分上下限 `constraints.credit_bounds` — 未接线缺口探针）**：在同目录另一会话 `sess-bounds-1` 中，连续两轮通过 `PLAN_UPDATE` 写入 `orchestrator.WRITABLE` 白名单中已声明的 `constraints.credit_bounds`（第 1 轮 `{"min_credits": 6, "max_credits": 8, "hard": true}`，第 2 轮 `{"min_credits": 3, "max_credits": 3, "hard": true}`），核验落库与求解结果是否服从新上下限。

#### 实验 3A：同一会话两轮修改目标学分请求/响应与持久化原文

第 1 轮（`state_version: 0 -> 1`，紧凑无损原文）：

```json
{"turn1_request":{"trusted_student_id":"stu-multi","session_id":"sess-multi-1","message":"本学期目标学分设为3学分","expected_state_version":0},"turn1_response":{"request_id":"ac7974233e6a4bd197ceded9ff8c7563","session_id":"sess-multi-1","student_id":"stu-multi","status":"ok","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"coverage":"PENDING","message":"规划求解已运行，毕业审核待核验。","plans":[],"issues":[{"rule_id":"graduation-audit","status":"UNKNOWN","message":"缺少适用的毕业规则审核服务，无法核定毕业条件。","code":"AUDIT_UNAVAILABLE","course_codes":[],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"CREDIT_AUDIT_SERVICE_MISSING"}],"intent":{"intent_type":"PLAN_UPDATE","entities":{"identity_candidates":[],"goal":{"target_credits":3,"partial":true},"course_references":[]},"constraints":[],"state_delta":[{"operation":"ADD","target":"goal.target_credits","value":3,"expected_version":0}],"business_action":null,"needs_clarification":false,"clarification_question":null,"clarification_info":null,"source":"mock","prompt_version":"pathpilot-intent-v1.2.0","request_id":"ac7974233e6a4bd197ceded9ff8c7563","model":null,"confidence":null,"read_only":false,"requires_confirmation":false,"error_code":null},"state_delta":[{"operation":"ADD","target":"goal.target_credits","value":3,"expected_version":0}],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock","audit":null,"planning":{"request_id":"ac7974233e6a4bd197ceded9ff8c7563","student_id":"stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"plan_version":null,"is_simulated":true,"plan_candidates":[{"candidate_id":"ac7974233e6a4bd197ceded9ff8c7563-PLAN-A","course_codes":["SIM-CS202"],"total_credits":3.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 1 门候选课程均存在于当前培养方案 sim-cs-2024 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#catalog","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-CS202"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#prereq","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:cs-2024","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":100.0,"TARGET_CREDITS":100.0},"soft_score_detail":{"total_score":100.0,"item_scores":{"TARGET_CREDITS":100.0},"neutral_scored_items":{},"weights":{"TARGET_CREDITS":1.0},"unknown_items":[],"unmet_preferences":[],"summary":"学分接近度 100.0 分（正好达到目标学分 3.0）","based_on_simulated_schedule":false},"selected_offerings":{"SIM-CS202":"SIM-OFF-CS202-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS202。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-multi","sim-doc:cs-2024#catalog","sim-doc:cs-2024#prereq","sim-schedule:cs-2024"],"label":"PLAN-A","is_simulated":true},{"candidate_id":"ac7974233e6a4bd197ceded9ff8c7563-PLAN-B","course_codes":["SIM-CS203"],"total_credits":3.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 1 门候选课程均存在于当前培养方案 sim-cs-2024 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#catalog","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-CS203"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#prereq","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:cs-2024","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":100.0,"TARGET_CREDITS":100.0},"soft_score_detail":{"total_score":100.0,"item_scores":{"TARGET_CREDITS":100.0},"neutral_scored_items":{},"weights":{"TARGET_CREDITS":1.0},"unknown_items":[],"unmet_preferences":[],"summary":"学分接近度 100.0 分（正好达到目标学分 3.0）","based_on_simulated_schedule":false},"selected_offerings":{"SIM-CS203":"SIM-OFF-CS203-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS202。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-multi","sim-doc:cs-2024#catalog","sim-doc:cs-2024#prereq","sim-schedule:cs-2024"],"label":"PLAN-B","is_simulated":true}],"planning_status":"OK","truncated":false,"enumerated_count":15,"infeasibility":null,"relaxations":[],"scenario_diff":null,"errors":[],"warnings":["待选课程中包含已通过课程，已从待选列表中剔除：SIM-CS101。"]}},"turn1_persisted":{"state_version":1,"revision":1,"state":{"goal.target_credits":3},"history_len":2}}
```

第 2 轮（`state_version: 1 -> 2`，紧凑无损原文）：

```json
{"turn2_request":{"trusted_student_id":"stu-multi","session_id":"sess-multi-1","message":"把目标学分改成7学分","expected_state_version":1},"turn2_response":{"request_id":"184ff34741014ba6ae76b63a2126c919","session_id":"sess-multi-1","student_id":"stu-multi","status":"ok","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"coverage":"PENDING","message":"规划求解已运行，毕业审核待核验。","plans":[],"issues":[{"rule_id":"graduation-audit","status":"UNKNOWN","message":"缺少适用的毕业规则审核服务，无法核定毕业条件。","code":"AUDIT_UNAVAILABLE","course_codes":[],"evidence_level":"UNKNOWN","source_ref":null,"curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":"CREDIT_AUDIT_SERVICE_MISSING"}],"intent":{"intent_type":"PLAN_UPDATE","entities":{"identity_candidates":[],"goal":{"target_credits":7,"partial":true},"course_references":[]},"constraints":[],"state_delta":[{"operation":"UPDATE","target":"goal.target_credits","value":7,"expected_version":1}],"business_action":null,"needs_clarification":false,"clarification_question":null,"clarification_info":null,"source":"mock","prompt_version":"pathpilot-intent-v1.2.0","request_id":"184ff34741014ba6ae76b63a2126c919","model":null,"confidence":null,"read_only":false,"requires_confirmation":false,"error_code":null},"state_delta":[{"operation":"UPDATE","target":"goal.target_credits","value":7,"expected_version":1}],"profile":null,"memory_candidates":[],"plan":null,"clarification":null,"error":null,"source":"mock","audit":null,"planning":{"request_id":"184ff34741014ba6ae76b63a2126c919","student_id":"stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"plan_version":null,"is_simulated":true,"plan_candidates":[{"candidate_id":"184ff34741014ba6ae76b63a2126c919-PLAN-A","course_codes":["SIM-CS201","SIM-CS202"],"total_credits":7.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 2 门候选课程均存在于当前培养方案 sim-cs-2024 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-CS201","SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#catalog","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-CS201","SIM-CS202"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-CS201","SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#prereq","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-CS201","SIM-CS202"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:cs-2024","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":100.0,"TARGET_CREDITS":100.0},"soft_score_detail":{"total_score":100.0,"item_scores":{"TARGET_CREDITS":100.0},"neutral_scored_items":{},"weights":{"TARGET_CREDITS":1.0},"unknown_items":[],"unmet_preferences":[],"summary":"学分接近度 100.0 分（正好达到目标学分 7.0）","based_on_simulated_schedule":false},"selected_offerings":{"SIM-CS201":"SIM-OFF-CS201-01","SIM-CS202":"SIM-OFF-CS202-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS201。","unmet_preferences":[],"evidence_refs":["completed_courses:stu-multi","sim-doc:cs-2024#catalog","sim-doc:cs-2024#prereq","sim-schedule:cs-2024"],"label":"PLAN-A","is_simulated":true},{"candidate_id":"184ff34741014ba6ae76b63a2126c919-PLAN-B","course_codes":["SIM-CS202","SIM-CS203"],"total_credits":6.0,"valid":true,"has_unknown":false,"unknown_count":0,"hard_issues":[{"rule_id":"hard-course-exists","status":"PASS","message":"全部 2 门候选课程均存在于当前培养方案 sim-cs-2024 目录中。","code":"COURSE_EXISTS","course_codes":["SIM-CS202","SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#catalog","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-already-completed","status":"PASS","message":"候选课程中未包含已修课程。","code":"ALREADY_COMPLETED","course_codes":["SIM-CS202","SIM-CS203"],"evidence_level":"COMPUTED","source_ref":"completed_courses:stu-multi","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-prerequisite-met","status":"PASS","message":"候选课程对应的已核实先修规则均已满足。","code":"PREREQUISITE_MET","course_codes":["SIM-CS202","SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-doc:cs-2024#prereq","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null},{"rule_id":"hard-time-conflict","status":"PASS","message":"全部候选课程均具备已核实的上课时间，且各时间段互不重叠。","code":"TIME_CONFLICT","course_codes":["SIM-CS202","SIM-CS203"],"evidence_level":"SOURCE_BACKED","source_ref":"sim-schedule:cs-2024","curriculum":{"cohort":2024,"major_code":"SIM-CS","program_track":"standard","curriculum_id":"sim-cs-2024","curriculum_version":"sim-v1"},"verified_at":null,"unknown_reason":null}],"soft_score":{"total":85.0,"TARGET_CREDITS":85.0},"soft_score_detail":{"total_score":85.0,"item_scores":{"TARGET_CREDITS":85.0},"neutral_scored_items":{},"weights":{"TARGET_CREDITS":1.0},"unknown_items":[],"unmet_preferences":["总学分 6.0 与目标学分 7.0 相差 1.0 学分"],"summary":"学分接近度 85.0 分（与目标相差 1.0 学分）","based_on_simulated_schedule":false},"selected_offerings":{"SIM-CS202":"SIM-OFF-CS202-01","SIM-CS203":"SIM-OFF-CS203-01"},"diff_summary":"方案 B 相比方案 A：多了 SIM-CS203，少了 SIM-CS201。","unmet_preferences":["总学分 6.0 与目标学分 7.0 相差 1.0 学分"],"evidence_refs":["completed_courses:stu-multi","sim-doc:cs-2024#catalog","sim-doc:cs-2024#prereq","sim-schedule:cs-2024"],"label":"PLAN-B","is_simulated":true}],"planning_status":"OK","truncated":false,"enumerated_count":15,"infeasibility":null,"relaxations":[],"scenario_diff":null,"errors":[],"warnings":["待选课程中包含已通过课程，已从待选列表中剔除：SIM-CS101。"]}},"turn2_persisted":{"state_version":2,"revision":2,"state":{"goal.target_credits":7},"history":[{"role":"user","text":"本学期目标学分设为3学分","turn_index":0},{"role":"assistant","text":"规划求解已运行，毕业审核待核验。","turn_index":0},{"role":"user","text":"把目标学分改成7学分","turn_index":1},{"role":"assistant","text":"规划求解已运行，毕业审核待核验。","turn_index":1}]}}
```

#### 实验 3B：同一会话两轮修改 `constraints.credit_bounds` 缺口复核原文

```json
{
  "turn1_request": {
    "trusted_student_id": "stu-bounds",
    "session_id": "sess-bounds-1",
    "message": "学分上下限限制在6到8学分",
    "expected_state_version": 0
  },
  "turn1_persisted_state": {
    "constraints.credit_bounds": {
      "min_credits": 6,
      "max_credits": 8,
      "hard": true
    }
  },
  "turn1_candidates": [
    {
      "course_codes": [
        "SIM-CS201",
        "SIM-CS202"
      ],
      "total_credits": 7.0
    },
    {
      "course_codes": [
        "SIM-CS202",
        "SIM-CS203"
      ],
      "total_credits": 6.0
    }
  ],
  "turn2_request": {
    "trusted_student_id": "stu-bounds",
    "session_id": "sess-bounds-1",
    "message": "把学分上下限改为3到3学分",
    "expected_state_version": 1
  },
  "turn2_persisted_state": {
    "constraints.credit_bounds": {
      "min_credits": 3,
      "max_credits": 3,
      "hard": true
    }
  },
  "turn2_candidates": [
    {
      "course_codes": [
        "SIM-CS201",
        "SIM-CS202"
      ],
      "total_credits": 7.0
    },
    {
      "course_codes": [
        "SIM-CS202",
        "SIM-CS203"
      ],
      "total_credits": 6.0
    }
  ],
  "candidates_identical_despite_bounds_change": true
}
```

#### 结论（软目标多轮重求解已取证；硬性学分上下限未接线，精确列缺口）

- **实验 3A 已取证通过**：
  - 第 1 轮：`state_version` 由 `0 -> 1`，`chat_turn_state.revision = 1`，持久化 `state = {"goal.target_credits": 3}`，`PLAN-A` 为 `["SIM-CS202"]`（`total_credits=3.0`, `TARGET_CREDITS=100.0`）。
  - 第 2 轮（同一会话 `sess-multi-1`）：`state_version` 由 `1 -> 2`，`revision = 2`，持久化 `state = {"goal.target_credits": 7}` 且 `history` 完整保留 4 条双轮记录，`PLAN-A` 切换为 `["SIM-CS201", "SIM-CS202"]`（`total_credits=7.0`, `TARGET_CREDITS=100.0`），`PLAN-B` 为 `["SIM-CS202", "SIM-CS203"]`（`total_credits=6.0`, `TARGET_CREDITS=85.0`）。
- **实验 3B 精确缺口登记（硬性学分上下限 `min_credits`/`max_credits` 未接线）**：
  - 组员 4 规划模块 `planning.contracts.HardConstraints(min_credits, max_credits, credit_bounds_is_hard)` 与 `planning/hard_rules.py` 本身已完备（评测 `EVAL-03/04/14` 均已验证），但集成工作流存在三处断链：
    1. **`ai/intent_schema.py`（归组员 1）**：`ConstraintKey`（L114-125）无 `credit_bounds`，`GoalUpdate`（L183-188）仅有 `target_credits`，无 `min_credits` / `max_credits` 字段；
    2. **`backend/app/intent_gateway.py`（L50-74，归组员 3）**：不生成 `target="constraints.credit_bounds"` 的 `StateDelta`；
    3. **`backend/app/planning_workflow.py`（L41-50，归组员 3）**：尽管 `backend/app/orchestrator.py`（L23）的 `WRITABLE` 已允许将 `constraints.credit_bounds` 写入 `chat_turn_state`，但 `planning_workflow` 构造 `PlanRequest` 时**完全未读取 `state.get("constraints.credit_bounds")`、未构造 `HardConstraints`**，实测两轮修改 `[6, 8]` -> `[3, 3]` 后 `plan_candidates` 完全未变（`candidates_identical_despite_bounds_change: true`，第 2 轮仍返回 7.0 与 6.0 学分候选）。

---

### 4.4 D.4 版本确认门槛（`plan_version` / `confirmed`）

#### 代码审查与实跑做法

1. 检查 `backend/app/planning_workflow.py:55`：`return planning_payload(result, request, relaxations=relaxations)` 未传入 `version`，当前工作流输出的 `planning.plan_version` 恒为 `null`。
2. 检查契约门槛位置：`backend/app/contracts/v3.py` 中 `PlanningResultPayload.validate_result` 的确认门槛校验位于 **L506-515**（对应 RC4 早期稿 L490-494 语义）：
   - L508-510：`(version.status == "simulation") != self.is_simulated` -> 抛出 `ValueError("Plan version must match planning scope")`；
   - L511-515：`version.status == "confirmed" and (not self.plan_candidates or any(item.has_unknown or not item.valid for item in self.plan_candidates))` -> 抛出 `ValueError("Confirmation requires candidates with resolved checks")`。
3. 实跑三组验证：
   - **实验 4A**：以真实英语学院暂存目录 `uibe-2024-050201-none` 构造非模拟请求（`is_simulated=False`）运行 `solve`，得到 `has_unknown=True`（`unknown_count=3`）的真实候选后，经 `planning.adapter.planning_payload(res, req, version=PlanVersion(..., status="confirmed"))` 尝试确认；
   - **实验 4B**：以 `is_simulated=True` 的求解结果尝试挂载 `PlanVersion(..., status="confirmed")`；
   - **实验 4C**：在 `plan_versions` 写入 `status="draft"` 的 `plan-draft-1 (v1)`，经 `AgentOrchestrator.turn` 发送 `CONFIRM_PLAN` 意图，检验编排器当前是否执行正式确认写入。

#### 实跑结果原文

```json
{
  "part_4a_formal_has_unknown_confirmed_rejected": {
    "candidate_count": 2,
    "first_candidate_has_unknown": true,
    "first_candidate_unknown_count": 3,
    "is_simulated": false,
    "validation_error": "1 validation error for PlanningResultPayload\n  Value error, Confirmation requires candidates with resolved checks [type=value_error, input_value={'request_id': 'req-confi... 20000 个组合。']}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.12/v/value_error"
  },
  "part_4b_simulated_confirmed_rejected": {
    "is_simulated": true,
    "validation_error": "1 validation error for PlanningResultPayload\n  Value error, Plan version must match planning scope [type=value_error, input_value={'request_id': 'req-confi... 20000 个组合。']}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.12/v/value_error"
  },
  "part_4c_orchestrator_confirm_plan_proposal_only": {
    "response": {
      "request_id": "9c78fc2047cb4233a1bfa9163424fffa",
      "session_id": "sess-confirm-1",
      "student_id": "stu-confirm",
      "status": "ok",
      "curriculum": {
        "cohort": 2024,
        "major_code": "SIM-CS",
        "program_track": "standard",
        "curriculum_id": "sim-cs-2024",
        "curriculum_version": "sim-v1"
      },
      "coverage": "PENDING",
      "message": "请确认操作提案。",
      "plans": [],
      "issues": [],
      "intent": {
        "intent_type": "CONFIRM_PLAN",
        "entities": {
          "identity_candidates": [],
          "course_references": [],
          "plan_version": 1
        },
        "constraints": [],
        "state_delta": [],
        "business_action": {
          "action": "CONFIRM_PLAN",
          "target_id": "plan-draft-1",
          "target_version": 1,
          "curriculum": {
            "cohort": 2024,
            "major_code": "SIM-CS",
            "program_track": "standard",
            "curriculum_id": "sim-cs-2024",
            "curriculum_version": "sim-v1"
          },
          "requires_confirmation": true
        },
        "needs_clarification": false,
        "clarification_question": null,
        "clarification_info": null,
        "source": "mock",
        "prompt_version": "pathpilot-intent-v1.2.0",
        "request_id": "9c78fc2047cb4233a1bfa9163424fffa",
        "model": null,
        "confidence": null,
        "read_only": false,
        "requires_confirmation": true,
        "error_code": null
      },
      "state_delta": [],
      "profile": null,
      "memory_candidates": [],
      "plan": null,
      "clarification": null,
      "error": null,
      "source": "mock",
      "audit": null,
      "planning": null
    },
    "plan_versions_row_after": {
      "student_id": "stu-confirm",
      "session_id": "sess-confirm-1",
      "curriculum_fk": 1,
      "plan_id": "plan-draft-1",
      "version": 1,
      "status": "draft",
      "created_at": "2026-12-08T00:00:00+00:00",
      "simulated": 0
    }
  }
}
```

#### 结论（契约门槛已实证生效；正式确认/回滚工作流未实现，属 H–K 缺口归组员 3）

- **实验 4A 实证通过**：含 `has_unknown=True` 的真实暂存目录候选尝试以 `status="confirmed"` 封装时，被 `PlanningResultPayload.validate_result`（`backend/app/contracts/v3.py:511-515`）当场拒绝：`Value error, Confirmation requires candidates with resolved checks`。
- **实验 4B 实证通过**：模拟结果（`is_simulated=True`）尝试以 `status="confirmed"` 封装时，被 L508-510 当场拒绝：`Value error, Plan version must match planning scope`。
- **实验 4C 现状与缺口（H–K 归组员 3）**：`AgentOrchestrator.turn`（`backend/app/orchestrator.py:207-215`）目前仅对 `MEMORY_ACTIONS`（`CONFIRM_MEMORY` / `DELETE_MEMORY`）实现了 `propose`/`execute` 生命周期，收到 `CONFIRM_PLAN` 后仅返回只读提案 `message="请确认操作提案。"` 且 `planning=null`，数据库 `plan_versions` 中记录仍保持 `status="draft"`。`ChatContextBuilder.validate_plan_proposal`（`backend/app/chat_context.py:81-103`）已具备只读校验，但正式方案落库、确认、回滚及对应回执链路尚未接线（H–K 责任归组员 3）。

---

### 4.5 D.5 归属键口径与 `curriculum_dictionary.json` 现状复核

#### 代码审查与实跑做法

1. 核查外层上下文五字段键构造：`ChatContextBuilder.build()`（`backend/app/chat_context.py:26-29`）直接从 SQLite `curricula` 表读出 `(cohort, major_code, program_track, curriculum_id, curriculum_version)` 构造 `CurriculumKey`；英语学院 Phase 1 暂存数据采用 provisional 命名 `curriculum_id="uibe-{cohort}-{major}-{track}"`、`curriculum_version="1"`。
2. 实跑校验：对 `uibe-2024-050201-none` 两侧均持 provisional `"1"` 时执行 `prerequisite_input`（及 4.1 节全链路 `planning_payload`）；随后将上下文 `curriculum_version` 改为 `"2"` 与暂存记录 `"1"` 交叉调用 `prerequisite_input`，验证跨版本拦截。
3. 自动化审计 `data/curriculum_dictionary.json` 全部 2024 / 2025 级条目，统计 `curriculum_id` 与 `curriculum_version` 回填数量。

#### 实跑与审计原文

```json
{
  "context_curriculum_key": {
    "cohort": 2024,
    "major_code": "050201",
    "program_track": "none",
    "curriculum_id": "uibe-2024-050201-none",
    "curriculum_version": "1"
  },
  "matched_provisional_v1_rule_count": 6,
  "mismatched_v2_vs_v1_error": "ScopeError: Prerequisite does not belong to the planning context",
  "dictionary_version": "uibe-2024-2025",
  "dictionary_audit": {
    "2024": {
      "major_count": 50,
      "track_count": 68,
      "entries_with_curriculum_id": 0,
      "entries_with_curriculum_version": 0,
      "sample_keys": [
        "label",
        "major_code",
        "tracks"
      ]
    },
    "2025": {
      "major_count": 53,
      "track_count": 68,
      "entries_with_curriculum_id": 0,
      "entries_with_curriculum_version": 0,
      "sample_keys": [
        "label",
        "major_code",
        "tracks"
      ]
    }
  }
}
```

#### 结论（两侧一致可通过校验；字典未回填风险属组员 2/3）

- **归属键校验口径清晰且严格**：外层上下文与暂存目录/先修记录两侧均持 provisional `curriculum_version="1"` 时，`StagedCurriculumRepository` 与 `planning/adapter.py` 归属校验完整通过（读出 6 条明确先修规则）；只要任意一字段不一致（如 `"2"` vs `"1"`），立即抛出 `ScopeError: Prerequisite does not belong to the planning context`。
- **字典未回填现状与风险（归组员 2/3）**：
  - `data/curriculum_dictionary.json`（`version: "uibe-2024-2025"`）包含 2024 级 50 个专业 / 68 个培养方向、2025 级 53 个专业 / 68 个培养方向，每条记录仅含 `["label", "major_code", "tracks"]`，**`curriculum_id` 与 `curriculum_version` 回填数均为 0**。
  - **风险**：当前英语学院 Phase 1（`data/course_prereq.sample.json`）与未合入的 Phase 2（`a4f0a73`）均使用 provisional `"1"`，一旦后续正式导入时目录字典与数据库 `curricula` 表的 `curriculum_id`/`curriculum_version` 口径未统一回填，可能导致 `CurriculumResolver` 解析与 `StagedCurriculumRepository` / `planning/adapter.py` 五字段等值校验失配（`ScopeError` 或查空）。

---

## 5. 缺口与责任清单（对照集成分支验收表）

对照 `docs/integration/system-v1-acceptance.md` 与 `docs/member3/D06-acceptance.md`，逐项汇总 `8fbd768` 现状、缺口环节与责任方（E/H–K/L/M/N 不代签，仅如实登记现状）：

| 验收表项 | 集成分支既有状态 | 本次独立核验观察与缺口具体环节 | 责任方 |
| --- | --- | --- | --- |
| A 两届真实数据 | 英语学院 Phase 1 暂存通过；目标学院待覆盖 | 已复核 6 方案 / 641 课 / 34 明确先修 / 607 未提及与 2 份 PDF SHA-256；**缺口**：① 目标学院 Phase 2（`a4f0a73`）尚未合入 `integration/system-v1`；② `data/curriculum_dictionary.json` 尚未回填 `curriculum_id`/`curriculum_version`；③ 英语学院样本 `ESP322.category` 含提取噪声 `"1 门课程）"` | 组员 2（数据与回填）、组员 3（合入集成） |
| B 隔离 | 暂存重开隔离通过；学生会话/正式方案待验收 | 复核 `StagedCurriculumRepository` 缺失版本查空、五字段归属键严格校验通过；正式业务库迁移仍停留在 `002_demo_persistence.sql`（`curricula.simulated CHECK (simulated = 1)`） | 组员 3 |
| C、D 解析与记忆 | D05 合入并通过单测；Mock 闭环待实现 | **缺口**：`MockIntentGateway` 产出 `source="mock", simulated=1` 候选，被 `MemoryLifecycle._target` / `MemoryRepository` / `is_effective` / SQLite CHECK 拒绝确认，无法在 Mock 模式下走通单记录全生命周期 | 组员 3（模拟作用域生命周期策略）、组员 1（真实 Qwen 接入） |
| E 学分审核 | **BLOCKED** | **不代签，仅录现状**：`planning_workflow.py` 始终返回 `audit=None` 及 `issues[0]=AUDIT_UNAVAILABLE (UNKNOWN)`；组员 2 `CreditAudit`（在 `a4f0a73`）尚未合入 `integration/system-v1` 并接入编排器 | 组员 2、组员 3 |
| F、G 求解与局部修改 | 规划代码已纳入；暂存目录/审核/长期记忆同求解待组员 3、4 | **我方半边已取证项**：① 暂存真实目录经 `AgentOrchestrator -> planning_workflow -> solve -> planning_payload` 求解通过且产出真实 PDF 页码 `source_ref`；② 信任长期记忆（`avoid_early_class`）经 D05 确认+跨会话召回已证实改变软评分与 `PLAN-A/B` 排序；③ 同一会话连续两轮 `goal.target_credits` 更新持久化与重求解通过；④ 契约层 `has_unknown=True` / `is_simulated=True` 禁止 `confirmed` 门槛生效。<br>**精确缺口**：① 硬性学分上下限 `constraints.credit_bounds -> HardConstraints(min_credits, max_credits, credit_bounds_is_hard)` 在 `ai/intent_schema.py`、`backend/app/intent_gateway.py`、`backend/app/planning_workflow.py` 三处均未接线；② `planning_workflow.py` 仅映射 2 项长期偏好（未映射其余 `ConstraintKey` 与 `preferred_course_groups`）；③ `business_http.py` 仍写死 `synthetic_catalog=demo_catalog()` 未切暂存目录；④ 毕业审核（E）未合入，无法与求解同次返回有效 `audit` | 组员 1（`credit_bounds` 意图 Schema）、组员 3（`intent_gateway`、`planning_workflow` 硬上下限与偏好补齐、`business_http` 接暂存目录）、组员 2（提供审核服务）；组员 4 `planning/` 侧核心能力已就绪 |
| H–K 正式执行与模拟隔离 | 未验收 / **BLOCKED** | **不代签，仅录现状**：`planning_workflow.py` 未传 `plan_version`；`orchestrator.py` 收到 `CONFIRM_PLAN` 仅返回提案，`plan_versions` 保持 `draft`；正式切换、确认、回滚及写入隔离尚未实现 | 组员 3 |
| L 真实 HTTP | `system-v1-acceptance.md` 标 BLOCKED；`D06-acceptance.md` 标隔离开发模式 PASS | **不代签，仅录现状**：已复现 `scripts/verify_system_workflow_http.py` 全部 5 步请求与 `artifacts/system-v1/workflow-http.json` 一致；但目前仅支持隔离开发身份、2 条 Mock 语句与合成课表，非生产受信身份与完整多轮业务入口 | 组员 3 |
| M 浏览器 | **BLOCKED** | **不代签，仅录现状**：本次未运行前端构建与浏览器联调 | 组员 3、组员 5 |
| N 真实 Qwen | 未执行 / **BLOCKED** | **不代签，仅录现状**：`tests/test_qwen_provider.py` 按约束未运行，真实网关配置与多轮运行尚未执行 | 组员 1、组员 3 |

---

## 6. 总体结论

### 6.1 对组长联调清单（1–7 项）的覆盖情况

| 清单编号 | 对应联调核验主题 | 本次证据覆盖结论 | 说明 |
| --- | --- | --- | --- |
| **1** | 基线谱系、我方模块零漂移评估、全量测试与 14/14 评测 | **已覆盖** | `c08a503`/`d0a0d4f`/`11872a9` 均在 `8fbd768` 祖先链；`planning/adapter.py` 5 行合并适配已评估无回归；评测 14/14、单测 442+1（唯一失败因 sparse-checkout 排除 PDF，提取后独立导入复核通过） |
| **2** | 真实 HTTP 工作流实跑复现与既有制品对照 | **已覆盖** | 本地 Uvicorn `127.0.0.1:18765` 实跑 `verify_system_workflow_http.py` 退出码 0，与 `artifacts/system-v1/workflow-http.json` 业务字段逐项一致 |
| **3** | 真实暂存目录（英语学院 Phase 1）经工作流参与求解并产出真实 PDF 页码证据 | **已覆盖** | 经未修改 `AgentOrchestrator.turn -> planning_workflow -> solve -> planning_payload` 实跑产出真实课程 `["ENG184", "ESP320", "ESP321"]` 与真实 PDF 证据 `2024/07_英语学院本科培养方案.pdf#page=6` |
| **4** | 长期记忆（D05）参与软约束评分排序 | **部分覆盖（含明确缺口）** | 非 mock/simulated 信任记录的 D05 确认→跨会话召回→软评分/排序改变已实证；但 Mock 候选被 D05/DB 约束拦截无法确认、`planning_workflow` 仅映射 2 项偏好、HTTP 层未接记忆流程 |
| **5** | 同一会话多轮修改学分约束持久化与重求解 | **部分覆盖（含明确缺口）** | `goal.target_credits` 软目标双轮修改与持久化重求解已实证（`PLAN-A` 从 3 学分切换至 7 学分）；但**硬性学分上下限 `constraints.credit_bounds -> HardConstraints`** 在 `ai/intent_schema.py`、`intent_gateway.py`、`planning_workflow.py` 三处均未接线 |
| **6** | 版本确认门槛（`has_unknown=True` 禁止 `confirmed`）与五字段归属键口径核验 | **已覆盖** | 实证 `PlanningResultPayload` 契约层拦截 `has_unknown=True` 与 `is_simulated=True` 确认尝试；实证 provisional `"1"` 两侧一致通过、跨版本 `"2"` 被拒；复核 `curriculum_dictionary.json` 0 条回填现状 |
| **7** | 正式确认/回滚（H–K）、毕业审核（E）、Phase 2 目标学院入干、前端浏览器（M）与真实 Qwen（N） | **未覆盖（不属组员 4 签发范围）** | 如实登记现状与责任方（组员 3/2/5/1），待对应模块接线与联调完成后由各自责任方补齐证据 |

### 6.2 D7 剩余卡点与合入 `main` 门槛影响

1. **组员 4（`planning/`）自身模块状态**：核心求解器、硬规则、软评分、放宽建议、情景模拟及 `planning/adapter.py` 契约适配层在 `8fbd768` 上均工作正常，评测 `14/14` 全通过，无阻断性缺陷。
2. **D7 联调剩余关键卡点（主要位于集成层与上下游模块）**：
   - **数据与审核卡点（组员 2 / 3）**：目标学院 Phase 2（`a4f0a73`）与 `CreditAudit` 尚未合入 `integration/system-v1`；`data/curriculum_dictionary.json` 尚未回填 `curriculum_id`/`curriculum_version`；真实教学班课表缺失导致时间冲突与时间偏好持续 `UNKNOWN`。
   - **规划工作流接线卡点（组员 1 / 3）**：硬性学分上下限 `constraints.credit_bounds -> HardConstraints` 未在 AI 契约、`MockIntentGateway` 与 `planning_workflow.py` 贯通；`business_http.py` 仍硬编码 `synthetic_catalog` 且未接入暂存目录与多轮/记忆交互；Mock/simulated 记忆同记录闭环被 D05 授权规则阻断。
   - **正式执行与端到端闭环卡点（组员 3 / 5 / 1）**：H–K 正式切换/确认/回滚、M 浏览器联调、N 真实 Qwen 多轮运行及 RC4 全员同 SHA 冻结确认均未完成。
3. **对合入 `main` 门槛的影响**：结合上述实证与缺口，当前 `integration/system-v1`（`8fbd768`）虽已跑通合成课表 HTTP 求解及暂存目录/信任长期记忆/目标学分重求解的编排层验证，但验收表 E、H–K、M、N 以及 F/G 中硬性学分上下限与审核同求解仍存在明确阻塞项，**组员 4 侧不建议在现阶段跳过上述门槛直接合入 `main`；最终是否合入 `main` 的正式裁定权仍归组员 3**。
