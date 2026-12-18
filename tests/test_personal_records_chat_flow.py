"""Regression tests for passing personal workspace courses & grades into planning chat."""
import json

from fastapi.testclient import TestClient

from ai.agent_protocol import AgentModelResponse
from ai.provider import ModelResponse, ProviderConfig, QwenProvider
from backend.app.business_http import TARGET_KEY, app, initialize_dev
from backend.app.native_facts import NativeFacts
from backend.app.official_evidence import COURSE, RECORD, evidenced_domains, unproved_domain

KEY = TARGET_KEY.model_dump()


def _record_result(records):
    return {
        "status": "ok",
        "tool": "student_records",
        "curriculum": KEY,
        "data": {"records": records, "record_status": "PARTIAL", "total": len(records), "next_offset": None},
        "evidence_ids": [],
    }


def test_facts_keep_valid_archive_grades_and_block_fabrication_or_upgrade():
    records = [
        {
            "course_code": "CMP330",
            "catalog_name": "程序设计基础",
            "completion_status": "PASSED",
            "source_type": "USER_DECLARED",
            "confirmed": False,
            "declared_grade": 92.0,
        },
        {
            "course_code": "AIT202",
            "catalog_name": "人工智能导论",
            "completion_status": "IN_PROGRESS",
            "source_type": "USER_DECLARED",
            "confirmed": False,
        },
    ]
    receipt = _record_result(records)
    assert evidenced_domains([receipt]) == {RECORD}
    facts = NativeFacts([receipt], KEY)

    # 1. Valid archive grade with code + title passes grounding and evidence gate.
    ok_full = "按你学业档案录入的自报成绩，《程序设计基础》（CMP330）已通过、92 分，说明编程基础较扎实。"
    clean, withheld, _ = facts.ground(ok_full, "结合我的成绩给建议", [], KEY["curriculum_id"])
    assert "92 分" in clean and "程序设计基础" in clean and withheld == 0

    # 2. Valid archive grade by Chinese title only (without code) is preserved.
    ok_title = "按你学业档案录入的自报成绩，《程序设计基础》92 分，建议继续往开发方向深入。"
    clean_t, withheld_t, _ = facts.ground(ok_title, "结合我的成绩给建议", [], KEY["curriculum_id"])
    assert "程序设计基础" in clean_t and "92 分" in clean_t and withheld_t == 0

    # 3. Multi-course, multi-status archive summary sentence & bulleted list are preserved.
    ok_multi = "按你学业档案录入的记录，《程序设计基础》（CMP330）已通过（92 分），《人工智能导论》（AIT202）正在修读。"
    clean_m, withheld_m, _ = facts.ground(ok_multi, "看看我的已修和在修", [], KEY["curriculum_id"])
    assert "CMP330" in clean_m and "AIT202" in clean_m and withheld_m == 0

    ok_bullets = (
        "按你学业档案录入的自报记录：\n"
        "- 《程序设计基础》（CMP330）已通过，92 分。\n"
        "- 《人工智能导论》（AIT202）正在修读。"
    )
    clean_b, withheld_b, _ = facts.ground(ok_bullets, "看看我的已修和在修", [], KEY["curriculum_id"])
    assert "CMP330" in clean_b and "92 分" in clean_b and "AIT202" in clean_b and withheld_b == 0

    # 4. Fabricated score is blocked.
    bad_score = "按你学业档案录入的自报成绩，《程序设计基础》（CMP330）99 分。"
    clean_bad, withheld_bad, _ = facts.ground(bad_score, "结合我的成绩给建议", [], KEY["curriculum_id"])
    assert "99 分" not in clean_bad and withheld_bad >= 1

    # 5. Upgrading USER_DECLARED to official/verified school transcript is blocked.
    upgraded = "教务已核验你通过了《程序设计基础》（CMP330），成绩 92 分。"
    clean_up, withheld_up, _ = facts.ground(upgraded, "结合我的成绩给建议", [], KEY["curriculum_id"])
    assert "CMP330" not in clean_up and withheld_up >= 1

    # 6. Unproved catalog facts (credits/category) remain blocked without a course receipt.
    catalog_claim = "按你学业档案录入的记录，CMP330 是 4 学分的专业必修课。"
    assert unproved_domain(catalog_claim, {RECORD}) == COURSE
    clean_cat, withheld_cat, _ = facts.ground(catalog_claim, "结合我的成绩给建议", [], KEY["curriculum_id"])
    assert "4 学分" not in clean_cat and withheld_cat >= 1


def test_consultation_receives_saved_courses_and_grades_and_review_keeps_advice(tmp_path, monkeypatch):
    db_path = tmp_path / "archive-chat.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2025)
    for k, v in dict(
        DEV_DB=str(db_path),
        DEV_TOKEN="p" * 32,
        IDENTITY_MODE="isolated-dev",
        AI_MODE="qwen",
        AGENT_PROTOCOL="native",
    ).items():
        monkeypatch.setenv("PATHPILOT_" + k, v)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    monkeypatch.setattr(ProviderConfig, "check_real_call", lambda self: None)

    seen_consultation_payloads = []
    seen_review_payloads = []

    def fake_chat_json(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        if stage == "task_decision":
            return ModelResponse(
                json.dumps({"operation": "advice"}, ensure_ascii=False),
                request_id, "fixture", "qwen", "",
            )
        if stage == "answer_review":
            seen_review_payloads.append(data)
            return ModelResponse(
                json.dumps({"keep": list(range(len(data["paragraphs"])))}, ensure_ascii=False),
                request_id, "fixture", "qwen", "",
            )
        return ModelResponse("{}", request_id, "fixture", "qwen", "")

    def fake_chat_tools(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        seen_consultation_payloads.append((messages[0]["content"], data))
        if data.get("saved_course_records"):
            by_code = {row["course"]: row for row in data["saved_course_records"]}
            c1 = by_code["CMP330"]
            c2 = by_code["AIT202"]
            text = (
                f"按你学业档案录入的自报成绩，《{c1['name']}》（CMP330）已通过、92 分，"
                f"说明你的编程实践基础比较扎实；《{c2['name']}》（AIT202）正在修读。"
                "建议下一步结合这门高分基础课，多做偏工程落地的实践练习。"
            )
        else:
            text = "可以先聊聊你目前感兴趣的学科方向。"
        return AgentModelResponse(text, (), request_id, "fixture", None, None, 10, "native")

    monkeypatch.setattr(QwenProvider, "chat_json", fake_chat_json)
    monkeypatch.setattr(QwenProvider, "chat_tools", fake_chat_tools)

    headers = {"Authorization": "Bearer " + "p" * 32}
    with TestClient(app, headers=headers) as client:
        # 1. Before saving any records, consultation payload does NOT carry saved_course_records.
        sid = client.post("/sessions").json()["session_id"]
        r0 = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "聊聊我下一步怎么学习？"},
            headers={"X-State-Version": "0", "accept": "application/x-ndjson"},
        )
        assert r0.status_code == 200, r0.text
        assert "saved_course_records" not in seen_consultation_payloads[-1][1]
        assert seen_review_payloads[-1]["evidence"] == []

        # 2. Save courses & grades in the left-sidebar personal workspace.
        s1 = client.put("/personal-workspace/records/CMP330", json={"state_version": 0, "status": "PASSED", "grade": 92})
        assert s1.status_code == 200, s1.text
        v1 = s1.json()["state_version"]
        s2 = client.put("/personal-workspace/records/AIT202", json={"state_version": v1, "status": "IN_PROGRESS"})
        assert s2.status_code == 200, s2.text
        v2 = s2.json()["state_version"]

        # 3. Ask for personalized advice in planning chat.
        r1 = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "结合我已修课程和成绩，分析一下我的优势和下一步怎么学？"},
            headers={"X-State-Version": str(v2), "accept": "application/x-ndjson"},
        )
        assert r1.status_code == 200, r1.text
        event = json.loads(r1.text.strip().splitlines()[-1])
        answer = event["result"]["message"]

        sys_prompt, payload = seen_consultation_payloads[-1]
        assert "saved_course_records" in sys_prompt
        saved_map = {row["course"]: row for row in payload["saved_course_records"]}
        assert saved_map["CMP330"]["status"] == "PASSED"
        assert saved_map["CMP330"]["declared_grade"] == 92.0
        assert saved_map["CMP330"]["name"] == "程序设计基础"
        assert saved_map["AIT202"]["status"] == "IN_PROGRESS"
        assert "declared_grade" not in saved_map["AIT202"]

        # Review also receives the student_records evidence snapshot.
        review_evidence = seen_review_payloads[-1]["evidence"]
        assert any(row["tool"] == "student_records" for row in review_evidence)
        rec_rows = {
            r["course_code"]: r
            for row in review_evidence if row["tool"] == "student_records"
            for r in row["data"]["records"]
        }
        assert rec_rows["CMP330"]["declared_grade"] == 92.0
        assert rec_rows["CMP330"]["catalog_name"] == "程序设计基础"

        # Personalized advice referencing saved course & grade survives grounding & review.
        assert "92 分" in answer
        assert saved_map["CMP330"]["name"] in answer
        assert saved_map["AIT202"]["name"] in answer


def test_recommendation_objective_extraction_receives_saved_grades(tmp_path, monkeypatch):
    db_path = tmp_path / "rec-grades.sqlite"
    initialize_dev(db_path, phase2=True, cohort=2025)
    for k, v in dict(
        DEV_DB=str(db_path),
        DEV_TOKEN="p" * 32,
        IDENTITY_MODE="isolated-dev",
        AI_MODE="qwen",
        AGENT_PROTOCOL="native",
    ).items():
        monkeypatch.setenv("PATHPILOT_" + k, v)
    monkeypatch.setattr(ProviderConfig, "from_env", lambda: ProviderConfig("http://unused", "fixture", "fake"))
    monkeypatch.setattr(ProviderConfig, "check_real_call", lambda self: None)

    seen_objective_inputs = []

    def fake_chat_json(self, messages, *, request_id, stage="", **kw):
        data = json.loads(messages[-1]["content"])
        if "recorded_courses" in data:
            seen_objective_inputs.append(data)
            return ModelResponse(
                json.dumps(
                    {"objectives": [{"skill": "数据库开发", "domains": ["数据库"], "terms": ["数据库"], "weight": "core"}]},
                    ensure_ascii=False,
                ),
                request_id, "fixture", "qwen", "",
            )
        if stage == "task_decision":
            return ModelResponse(
                json.dumps({"operation": "recommend_courses", "count": 2, "goal_quote": "数据库开发"}, ensure_ascii=False),
                request_id, "fixture", "qwen", "",
            )
        return ModelResponse("{}", request_id, "fixture", "qwen", "")

    monkeypatch.setattr(QwenProvider, "chat_json", fake_chat_json)
    monkeypatch.setattr(
        QwenProvider,
        "chat_tools",
        lambda self, messages, *, request_id, **kw: AgentModelResponse(
            "结合你学业档案录入的记录，《程序设计基础》自报 92 分，推荐继续修读数据库相关课程。",
            (), request_id, "fixture", None, None, 10, "native",
        ),
    )

    headers = {"Authorization": "Bearer " + "p" * 32}
    with TestClient(app, headers=headers) as client:
        s1 = client.put("/personal-workspace/records/CMP330", json={"state_version": 0, "status": "PASSED", "grade": 92})
        assert s1.status_code == 200, s1.text
        v1 = s1.json()["state_version"]
        sid = client.post("/sessions").json()["session_id"]

        res = client.post(
            "/chat/turn",
            json={"session_id": sid, "message": "我的目标是数据库开发，结合我已修课程和成绩推荐两门课"},
            headers={"X-State-Version": str(v1), "accept": "application/x-ndjson"},
        )
        assert res.status_code == 200, res.text
        assert seen_objective_inputs, "objective extraction should run"
        recorded = seen_objective_inputs[-1]["recorded_courses"]
        assert ["程序设计基础", "PASSED", "自报92分"] in recorded


def test_native_facts_keeps_cited_recorded_bullets_general_attributes_and_audit_summaries():
    pdf = {"verification": "verified", "file": "official.pdf", "page": 4}
    key = TARGET_KEY.model_dump()
    results = [
        {
            "status": "ok",
            "tool": "student_records",
            "curriculum": key,
            "data": {
                "records": [
                    {
                        "course_code": "AIT303",
                        "catalog_name": "强化学习",
                        "catalog_credits": 2,
                        "completion_status": "PASSED",
                        "source_type": "USER_DECLARED",
                        "confirmed": False,
                        "declared_grade": 88.0,
                    },
                    {
                        "course_code": "ENG598",
                        "catalog_name": "英语学术写作",
                        "catalog_credits": 3,
                        "completion_status": "PASSED",
                        "source_type": "USER_DECLARED",
                        "confirmed": False,
                        "declared_grade": 90.0,
                    },
                ]
            },
        },
        {
            "status": "ok",
            "tool": "course_details",
            "curriculum": key,
            "data": {
                "courses": [
                    {
                        "code": "AIT303",
                        "name": "强化学习",
                        "credits": 2,
                        "category": "专业课程",
                        "evidence": pdf,
                        "reference": "req:1",
                    },
                    {
                        "code": "MAT108",
                        "name": "高等数学（一）",
                        "credits": 4,
                        "category": "通修课程",
                        "attribute": "必修",
                        "evidence": pdf,
                        "reference": "req:2",
                    },
                ],
                "known_relations": [],
            },
        },
        {
            "status": "ok",
            "tool": "credit_audit",
            "curriculum": key,
            "data": {
                "simulated": False,
                "rule_issues": [
                    {
                        "rule_id": "cat-通修课程",
                        "status": "UNKNOWN",
                        "message": "仅按已录入记录估算，实际缺口可能更小或为零。通修课程已获 9 学分，要求 70，缺口上限为 61",
                        "evidence": pdf,
                        "reference": "req:3",
                    },
                    {
                        "rule_id": "cat-专业课程",
                        "status": "UNKNOWN",
                        "message": "仅按已录入记录估算，实际缺口可能更小或为零。专业课程已获 5 学分，要求 49，缺口上限为 44",
                        "evidence": pdf,
                        "reference": "req:4",
                    },
                ],
            },
        },
    ]
    facts = NativeFacts(results, key)
    draft = "\n".join([
        "根据你目前录入的学业档案记录，具体情况如下：",
        "- 强化学习（AIT303）：已通过，88 分，2 学分 [[req:1]]",
        "- 英语学术写作（ENG598）：已通过，90 分，3 学分",
        "- 高等数学（一）（MAT108，4 学分，通修必修）[[req:2]]",
        "- 通修课程：要求 70 学分，已获 9 学分，缺口上限为 61 学分",
        "- 专业课程：已获 5 学分，要求 49 学分，尚差 44 学分",
    ])
    grounded, withheld, _ = facts.ground(draft, "我的课程修了啥还差啥？", [], key["curriculum_id"])
    assert withheld == 0
    assert "AIT303" in grounded and "88 分" in grounded
    assert "ENG598" in grounded and "90 分" in grounded
    assert "MAT108" in grounded and "通修必修" in grounded
    assert "70 学分" in grounded and "61 学分" in grounded
    assert "49 学分" in grounded and "44 学分" in grounded

    # Fabricated audit totals and official-upgrade claims remain strictly rejected.
    assert not facts.supports("通修课程：要求 70 学分，已获 12 学分，尚差 58 学分")
    assert not facts.supports("教务确认你已通过 AIT303，88 分 [[req:1]]")

    # Even when only student_records + credit_audit ran (no course_details / search_courses),
    # recorded courses with catalog_credits and credit-audit summary lines survive grounding.
    audit_only_facts = NativeFacts([results[0], results[2]], key)
    audit_only_draft = "\n".join([
        "根据你目前录入的学业档案记录：",
        "- 强化学习（AIT303）：已通过，88 分，2 学分",
        "- 专业课程：已获 5 学分，要求 49 学分，缺口上限为 44 学分",
    ])
    grounded2, withheld2, _ = audit_only_facts.ground(audit_only_draft, "我的专业课还差啥？", [], key["curriculum_id"])
    assert withheld2 == 0
    assert "AIT303" in grounded2 and "88 分" in grounded2
    assert "49 学分" in grounded2 and "44 学分" in grounded2

