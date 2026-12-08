# 规划引擎输入输出 JSON 样例（组员 4 · D7 联调交付材料）

## 1. 用途与依据

- 响应组长 D7 联调材料要求第 3 项“完整输入输出 JSON 样例”，与交付说明配套使用。
- 候选提交：`c08a503bcb6891d6508be5d9cf35b0143fbcc238`（`feature/member4-planning`，锁定环境验证：全量 pytest 276 全绿，仅 `test_qwen_provider` 需联网密钥未跑；规划评测 14/14）。
- 数据来源：`origin/fix/course-prereq-p0` @ `11872a91943541a1bf6fa5642ea7d5b6d17412d9`（组员 2 最新真实数据，2025 英语专业 `uibe-2025-050201-none`）。
- 生成方式：在锁定环境（仓库根 `constraints-contracts.txt`）实跑 `planning/solver.py::solve` 与 `planning/adapter.py` 导出链（`export_plan_result` → `build_v3_planning_payload`）。下方 JSON 为 `model_dump(mode="json")` 逐字输出，非手写。

## 2. 用例与结果解读

- 用例：已修 `ENG183`/`ENG184`/`ENG185`（`VERIFIED`/`PASSED`），必选 `ENG186`，硬性学分上下限 6.0。
- `planning_status=INSUFFICIENT_CANDIDATES`：仅 1 个有效候选，按项目“至少两个有效候选”规则如实报告，并非求解失败。
- 缺已核实教学班数据 → `TIME_CONFLICT=UNKNOWN`（未补任何默认时间），`has_unknown=true`：该候选只能作草案/待核验候选，不可正式确认（对应组长口径“必要硬约束存在 UNKNOWN 只能作为待核验候选”）。
- `plan_version=null`：版本记录由后端在确认/回滚时写入，载荷已留字段位。
- 边界说明：输入为模块边界 `PlanRequest`；`CurriculumContext`（课程目录/先修/教学班）由组员 3 适配器从 Repository 组装，映射方式见 `member2-prereq-phase1-acceptance.md` §2.3 与交付说明第 4 项。

## 3. 输入（PlanRequest）

```json
{
  "request_id": "req-m4-d7-sample-001",
  "student_id": "stu-eng-001",
  "curriculum": {
    "cohort": 2025,
    "major_code": "050201",
    "program_track": "none",
    "curriculum_id": "uibe-2025-050201-none",
    "curriculum_version": "1"
  },
  "completed_courses": [
    {
      "course_code": "ENG183",
      "source_type": "VERIFIED",
      "confirmed": true,
      "completion_status": "PASSED",
      "curriculum_id": "uibe-2025-050201-none"
    },
    {
      "course_code": "ENG184",
      "source_type": "VERIFIED",
      "confirmed": true,
      "completion_status": "PASSED",
      "curriculum_id": "uibe-2025-050201-none"
    },
    {
      "course_code": "ENG185",
      "source_type": "VERIFIED",
      "confirmed": true,
      "completion_status": "PASSED",
      "curriculum_id": "uibe-2025-050201-none"
    }
  ],
  "candidate_courses": [
    "ENG186"
  ],
  "hard_constraints": {
    "min_credits": 6.0,
    "max_credits": 6.0,
    "credit_bounds_is_hard": true,
    "required_courses": [
      "ENG186"
    ],
    "excluded_courses": []
  },
  "soft_preferences": {
    "target_credits": null,
    "avoid_early_morning": false,
    "prefer_free_friday": false,
    "preferred_course_groups": []
  },
  "is_simulated": false,
  "scenario_note": null
}
```

## 4. 输出（PlanningResultPayload）

```json
{
  "request_id": "req-m4-d7-sample-001",
  "student_id": "stu-eng-001",
  "curriculum": {
    "cohort": 2025,
    "major_code": "050201",
    "program_track": "none",
    "curriculum_id": "uibe-2025-050201-none",
    "curriculum_version": "1"
  },
  "plan_version": null,
  "is_simulated": false,
  "plan_candidates": [
    {
      "candidate_id": "req-m4-d7-sample-001-PLAN-A",
      "course_codes": [
        "ENG186"
      ],
      "total_credits": 6.0,
      "valid": true,
      "has_unknown": true,
      "unknown_count": 1,
      "hard_issues": [
        {
          "rule_id": "hard-course-exists",
          "status": "PASS",
          "message": "全部 1 门候选课程均存在于当前培养方案 uibe-2025-050201-none 目录中。",
          "code": "COURSE_EXISTS",
          "course_codes": [
            "ENG186"
          ],
          "evidence_level": "SOURCE_BACKED",
          "source_ref": "2025/06_英语学院本科培养方案.pdf#page=13",
          "curriculum": {
            "cohort": 2025,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2025-050201-none",
            "curriculum_version": "1"
          },
          "verified_at": null,
          "unknown_reason": null
        },
        {
          "rule_id": "hard-already-completed",
          "status": "PASS",
          "message": "候选课程中未包含已修课程。",
          "code": "ALREADY_COMPLETED",
          "course_codes": [
            "ENG186"
          ],
          "evidence_level": "COMPUTED",
          "source_ref": "completed_courses:stu-eng-001",
          "curriculum": {
            "cohort": 2025,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2025-050201-none",
            "curriculum_version": "1"
          },
          "verified_at": null,
          "unknown_reason": null
        },
        {
          "rule_id": "hard-prerequisite-met",
          "status": "PASS",
          "message": "候选课程对应的已核实先修规则均已满足。",
          "code": "PREREQUISITE_MET",
          "course_codes": [
            "ENG186"
          ],
          "evidence_level": "SOURCE_BACKED",
          "source_ref": "2025/06_英语学院本科培养方案.pdf#page=13",
          "curriculum": {
            "cohort": 2025,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2025-050201-none",
            "curriculum_version": "1"
          },
          "verified_at": null,
          "unknown_reason": null
        },
        {
          "rule_id": "hard-time-conflict",
          "status": "UNKNOWN",
          "message": "课程 ENG186 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。",
          "code": "TIME_CONFLICT",
          "course_codes": [
            "ENG186"
          ],
          "evidence_level": "UNKNOWN",
          "source_ref": null,
          "curriculum": {
            "cohort": 2025,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2025-050201-none",
            "curriculum_version": "1"
          },
          "verified_at": null,
          "unknown_reason": "课程 ENG186 缺少已核实的教学班上课时间，当前无法判定是否存在排课重叠（未补全任何默认时间）。"
        },
        {
          "rule_id": "hard-credit-bounds",
          "status": "PASS",
          "message": "候选组合总学分 6.0 满足学生声明的硬性学分上下限。",
          "code": "CREDIT_BOUNDS",
          "course_codes": [
            "ENG186"
          ],
          "evidence_level": "USER_DECLARED",
          "source_ref": "request:req-m4-d7-sample-001#hard_constraints",
          "curriculum": {
            "cohort": 2025,
            "major_code": "050201",
            "program_track": "none",
            "curriculum_id": "uibe-2025-050201-none",
            "curriculum_version": "1"
          },
          "verified_at": null,
          "unknown_reason": null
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
        "summary": "未启用可计分的软偏好项，总分为 0.0。",
        "based_on_simulated_schedule": false
      },
      "selected_offerings": {},
      "diff_summary": "仅找到 1 个有效候选方案，无方案 B 可对比。",
      "unmet_preferences": [],
      "evidence_refs": [
        "2025/06_英语学院本科培养方案.pdf#page=13",
        "completed_courses:stu-eng-001",
        "request:req-m4-d7-sample-001#hard_constraints"
      ],
      "label": "PLAN-A",
      "is_simulated": false
    }
  ],
  "planning_status": "INSUFFICIENT_CANDIDATES",
  "truncated": false,
  "enumerated_count": 1,
  "infeasibility": null,
  "relaxations": [],
  "scenario_diff": null,
  "errors": [],
  "warnings": [
    "以下课程缺少已核实的教学班或上课时间，时间冲突项将标记为 UNKNOWN（未补默认时间）：ENG186。"
  ]
}
```

## 5. 复现方式

1. 环境：按仓库根 `constraints-contracts.txt` 锁定版本安装依赖；若 shell 注入了 `PYTHONNOUSERSITE=1`，运行前清空。
2. 数据：脚本通过 `git show origin/fix/course-prereq-p0:data/course_prereq.sample.json` 只读取数，不修改任何分支。
3. 脚本：见下方附录，在仓库根目录运行，打印并落盘两份 JSON。除 `REPO`/`OUT` 两个路径常量改为仓库根相对写法外，逻辑与实跑完全一致。

## 附录：生成脚本（实跑版，仅路径常量适配）

```python
# 一次性样例生成脚本：用组员2最新真实数据跑最小完整规划用例，导出真实输入输出 JSON（不提交、不改仓库）
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

REPO = "."  # 在仓库根目录运行
OUT = Path(".")  # JSON 输出目录（临时产物，勿提交）
sys.path.insert(0, REPO)

from backend.app.contracts.v3 import CurriculumKey
from planning.contracts import (
    CompletedCourse,
    Course,
    CurriculumContext,
    HardConstraints,
    PlanRequest,
)
from planning.adapter import (
    prerequisite_input,
    export_plan_result,
    build_v3_planning_payload,
)
from planning.solver import solve

raw = subprocess.run(
    ["git", "show", "origin/fix/course-prereq-p0:data/course_prereq.sample.json"],
    cwd=REPO, capture_output=True, check=True,
)
data = json.loads(raw.stdout.decode("utf-8"))
cur = next(c for c in data["curricula"] if c["key"]["curriculum_id"] == "uibe-2025-050201-none")
ck = CurriculumKey.model_validate(cur["key"])

courses = [
    Course(
        course_code=c["course_code"],
        course_name=c["course_name"],
        credits=c["credits"],
        course_group=c["course_group"],
        curriculum_id=ck.curriculum_id,
        evidence_state=c["catalog_evidence_state"],
        source_ref=f"{c['catalog_evidence']['file']}#page={c['catalog_evidence']['page']}",
        is_simulated=c["is_simulated"],
    )
    for c in cur["courses"]
]
ctx = CurriculumContext(
    curriculum=ck, catalog_evidence_state="VERIFIED",
    courses=courses, prerequisites=[], offerings=[], is_simulated=False,
)
staged = [
    SimpleNamespace(
        rule_id=p["rule_id"], curriculum=ck,
        course_code=p["course_code"], required_courses=p["required_courses"],
        evidence_state=p["evidence_state"],
        evidence=SimpleNamespace(file=p["evidence"]["file"], page=p["evidence"]["page"]),
    )
    for p in cur["prerequisites"]
]
ctx = ctx.model_copy(update={"prerequisites": prerequisite_input(staged, ctx)})

req = PlanRequest(
    request_id="req-m4-d7-sample-001",
    student_id="stu-eng-001",
    curriculum=ck,
    completed_courses=[
        CompletedCourse(
            course_code=code, source_type="VERIFIED", confirmed=True,
            completion_status="PASSED", curriculum_id=ck.curriculum_id,
        )
        for code in ["ENG183", "ENG184", "ENG185"]
    ],
    candidate_courses=["ENG186"],
    hard_constraints=HardConstraints(
        min_credits=6.0, max_credits=6.0, credit_bounds_is_hard=True,
        required_courses=["ENG186"],
    ),
    is_simulated=False,
)
res = solve(req, ctx)
exported = export_plan_result(res, expected_student_id="stu-eng-001", expected_curriculum=ck)
payload = build_v3_planning_payload(exported, expected_student_id="stu-eng-001", expected_curriculum=ck)

inp = json.dumps(req.model_dump(mode="json"), ensure_ascii=False, indent=2)
outp = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, indent=2)
(OUT / "m4_sample_input.json").write_text(inp, encoding="utf-8")
(OUT / "m4_sample_output.json").write_text(outp, encoding="utf-8")

head = subprocess.run(
    ["git", "rev-parse", "origin/fix/course-prereq-p0"],
    cwd=REPO, capture_output=True, check=True,
).stdout.decode().strip()
print("DATA_HEAD", head)
print("SOLVE_STATUS", res.status, "| candidates:", len(res.candidates),
      "| has_unknown:", res.candidates[0].has_unknown if res.candidates else None)
print("===INPUT_JSON_BEGIN===")
print(inp)
print("===INPUT_JSON_END===")
print("===OUTPUT_JSON_BEGIN===")
print(outp)
print("===OUTPUT_JSON_END===")
```
