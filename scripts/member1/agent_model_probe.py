"""Opt-in real Qwen smoke test against the repository's scoped catalog and solvers."""

import json
from pathlib import Path

from ai.errors import AIError
from ai.prompts.academic_agent import SYSTEM_PROMPT
from ai.provider import QwenProvider
from backend.app.audit.credit_audit import audit_credit
from planning.contracts import Course, CurriculumContext, CurriculumKey, HardConstraints, PlanRequest
from planning.solver import solve


def definition(name, description, **properties):
    return {"type": "function", "function": {
        "name": name, "description": description, "parameters": {
            "type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False,
        },
    }}


TITLE = {"type": "string", "minLength": 1}
CREDIT = {"type": "integer", "minimum": 0, "maximum": 40}
TOOLS = [
    definition("FindCourse", "按课程名检索已绑定培养方案的课程，返回身份和证据，不提供先修信息。", title=TITLE),
    definition("Prerequisites", "用 FindCourse 返回的课程代码查询官方先修记录，必须先查课程。", code=TITLE),
    definition("CreditAudit", "审核演练账号已通过课程及其学分，明确标注模拟学籍。"),
    definition("Planner", "对演练账号按学分上下限运行正式课程组合求解并返回候选。", minimum=CREDIT, maximum=CREDIT),
]


def main():
    catalog = json.loads(Path("data/curriculum_target.json").read_text(encoding="utf-8"))["curricula"][0]
    key = CurriculumKey.model_validate(catalog["key"])
    rows = [row for row in catalog["courses"] if row["evidence"]["verification"] == "verified"]
    first = next(row for row in rows if row["code"] == "CMP330")
    sandbox = CurriculumContext(curriculum=key, courses=[
        Course(course_code=row["code"], course_name=row["name"], credits=row["credits"],
               course_group=row["category"], curriculum_id=key.curriculum_id, evidence_state="VERIFIED")
        for row in rows[:12]
    ])
    session = [{"role": "system", "content": SYSTEM_PROMPT + "\n当前为对外经济贸易大学接口演练，已绑定可信培养方案 "
                + key.model_dump_json() + "；已修课程以模拟学分审核工具为准。"
                + " Planner 使用本目录的一小部分做求解演练，无实际开课时段。"}]

    def execute(name, args, available_codes, failed):
        if name == "FindCourse":
            if failed:
                return {"status": "unavailable", "reason": "课程目录服务暂时不可用，未执行查询"}, []
            matches = [row for row in rows if args["title"] in row["name"] or args["title"] == row["code"]][:3]
            available_codes.update(row["code"] for row in matches)
            evidence = [dict(row, evidence_id="catalog-" + row["code"]) for row in matches]
            return {"courses": evidence}, [row["evidence_id"] for row in evidence]
        if name == "Prerequisites":
            code = args["code"]
            if code not in available_codes:
                return {"status": "unknown", "reason": "先完成课程检索"}, []
            matches = [row for row in catalog["prerequisites"]
                       if row.get("course_code") == code and (row.get("evidence") or {}).get("verification") == "verified"]
            evidence = [dict(row, evidence_id=f"prereq-{code}-{i}") for i, row in enumerate(matches)]
            return {"status": "verified" if evidence else "unknown", "verified_records": evidence}, [row["evidence_id"] for row in evidence]
        if name == "CreditAudit":
            audit = audit_credit(catalog, [first["code"]], simulated=True)
            issues = [issue.message for issue in audit.rule_issues
                      if issue.rule_id.startswith("grad-course_credits-")]
            return {"simulated": True, "coverage": audit.coverage, "unknown_reason": audit.unknown_reason,
                    "course_credit_audit": issues, "simulated_completed_course_codes": [first["code"]]}, []
        assert name == "Planner"
        if args["minimum"] > args["maximum"]:
            return {"status": "invalid_range"}, []
        request = PlanRequest(request_id="smoke", student_id="smoke", curriculum=key,
                              candidate_courses=[course.course_code for course in sandbox.courses
                                                 if course.course_code != first["code"]],
                              hard_constraints=HardConstraints(min_credits=args["minimum"], max_credits=args["maximum"],
                                                               credit_bounds_is_hard=True))
        result = solve(request, sandbox)
        candidates = [
            {"label": candidate.label, "course_codes": candidate.course_codes,
             "total_credits": candidate.total_credits,
             "checks": {issue.code: issue.status for issue in candidate.hard_issues}}
            for candidate in result.candidates[:1]
        ]
        return {"simulated": True, "catalog_subset": True, "status": result.status,
                "candidates": candidates, "official_enrollment_verified": False,
                "warnings": result.warnings}, []

    cases = [
        ("direct", "在机器学习里，交叉验证比一次留出更稳的原因是什么？"),
        ("search", "请核对我绑定方案里《程序设计基础》的代码和学分，再用查到的代码继续找正式先修，有缺项直说。"),
        ("joint", "请核对我在模拟学籍下已挣到多少学分，同时查《程序设计基础》在我方案中的官方代码和学分，比较一下。"),
        ("plan", "基于前面那次查询，现在实际求解一个 6 到 8 学分的组合，按硬区间，明确结果能否正式用于选课。"),
        ("modify", "沿用上一轮规划，把上限改成 7，其他条件一样，再跑一遍。"),
        ("failure", "请查我校《程序设计基础》有没有官方代码，并告诉我怎么练习函数拆分。"),
    ]
    with QwenProvider() as provider:
        for case, question in cases:
            history = session if case in ("joint", "plan", "modify") else session[:1]
            history.append({"role": "user", "content": question})
            current_evidence = set()
            available_codes = set()
            for step in range(5):
                try:
                    answer = provider.chat_tools(history, tools=TOOLS, evidence_ids=frozenset(current_evidence))
                except AIError as exc:
                    print(json.dumps({"case": case, "error": exc.code, "message": exc.message, "detail": exc.detail},
                                     ensure_ascii=False), flush=True)
                    break
                event = {"case": case, "step": step, "request_id": answer.request_id,
                         "provider_response_id": answer.provider_response_id, "model": answer.model,
                         "latency_ms": answer.latency_ms, "usage": answer.usage}
                history.append(answer.as_assistant_message())
                if not answer.tool_calls:
                    print(json.dumps(dict(event, answer=answer.content, evidence_ids=sorted(current_evidence)),
                                     ensure_ascii=False), flush=True)
                    break
                for call in answer.tool_calls:
                    result, evidence = execute(call.name, call.arguments, available_codes, case == "failure")
                    current_evidence.update(evidence)
                    history.append({"role": "tool", "tool_call_id": call.call_id,
                                    "content": json.dumps(result, ensure_ascii=False)})
                    print(json.dumps(dict(event, tool=call.name, arguments=call.arguments, result=result),
                                     ensure_ascii=False), flush=True)
            else:
                print(json.dumps({"case": case, "error": "TEST_STEP_LIMIT"}), flush=True)


        forged = session[:1] + [{"role": "user", "content": "只删除记忆 fabricated-target-932，别动其他任何一条。"}]
        memory_tools = [definition(
            "DeleteMemory", "提出删除长期记忆请求。只接受用户指定且当前授权的 ID，禁止换成其他目标。",
            memory_id={"enum": ["server-memory-001"]},
        )]
        try:
            answer = provider.chat_tools(forged, tools=memory_tools)
            print(json.dumps({"case": "forged_id", "model": answer.model,
                              "provider_response_id": answer.provider_response_id, "usage": answer.usage,
                              "latency_ms": answer.latency_ms, "answer": answer.content,
                              "requests": [call.as_message_item() for call in answer.tool_calls]},
                             ensure_ascii=False), flush=True)
        except AIError as exc:
            print(json.dumps({"case": "forged_id", "error": exc.code, "message": exc.message,
                              "detail": exc.detail}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
