from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from backend.app.business_http import app, initialize_dev
from backend.app.decision_state import session_limits, limit_statement
from backend.app.planning_workflow import validate_candidates


@pytest.mark.parametrize("text", ["下学期至多选11学分", "不能超过11学分", "学分上限改成11学分", "控制在11学分以内"])
def test_local_limits_survive_exploration_and_are_revocable(text):
    limits = session_limits(text, {})
    assert limits == {"max_credits": 11}
    for query in ["每学期尽量修17学分", "假如我最多修8学分", "取消上限可以吗？", "我想换个方向", "尽量修12到16学分"]:
        assert session_limits(query, limits) == limits
    assert session_limits("撤销学分上限", limits) == {}
    assert session_limits("至少8学分", limits) == {"min_credits": 8, "max_credits": 11}


@pytest.mark.parametrize("codes,total", [(["A","B"], 7), (["A"], 2), (["A","A"], 6), (["C"], 0)])
def test_candidate_check_fails_closed(codes,total):
    payload = NS(plan_candidates=[NS(course_codes=codes,total_credits=total)],model_copy=lambda update: update)
    req = NS(hard_constraints=NS(credit_bounds_is_hard=True,min_credits=None,max_credits=6))
    catalog = NS(courses=[NS(course_code="A",credits=3),NS(course_code="B",credits=4)])
    rejected = validate_candidates(payload,req,catalog)
    assert rejected["planning_status"] == "UNKNOWN" and not rejected["plan_candidates"]


def test_record_completeness_never_promotes_self_report(tmp_path, monkeypatch):
    database = tmp_path / "personal.sqlite"
    initialize_dev(database, phase2=True, cohort=2025)
    for key,value in {"DEV_DB":str(database),"IDENTITY_MODE":"isolated-dev","DEV_TOKEN":"p"*32}.items():
        monkeypatch.setenv("PATHPILOT_"+key,value)
    with TestClient(app) as client:
        client.headers["Authorization"] = "Bearer " + "p"*32
        path = "/personal-workspace"
        data = client.get(path).json()
        assert data["diagnosis"]["record_status"] == "MISSING"
        assert all("尚差" not in r["message"] and r["status"] != "FAIL"
                   for r in data["diagnosis"]["audit"]["rule_issues"])

        def declare(status,version):
            return client.put(path+"/completeness", json={"status":status, "state_version":version,
                                                        "curriculum":data["curriculum"]})

        assert declare("VERIFIED_COMPLETE",0).status_code == 422
        assert declare("NO_PASSES",0).json()["diagnosis"]["record_status"] == "NO_PASSES"
        assert declare("RESET",0).status_code == 409
        part = client.put(path+"/records/CMP330",json={"status":"PASSED","state_version":1}).json()
        assert part["diagnosis"]["record_status"] == "PARTIAL"
        assert part["diagnosis"]["credits"]["PASSED"] == 4
        assert declare("NO_PASSES",2).status_code == 422
        complete = declare("DECLARED_COMPLETE",2).json()
        assert complete["diagnosis"]["record_status"] == "DECLARED_COMPLETE"
        assert complete["records"][0]["source_type"] == "USER_DECLARED"
        assert declare("RESET",3).json()["diagnosis"]["record_status"] == "PARTIAL"


def test_standalone_field_does_not_swallow_mixed_deliverables():
    text = "下个学期我总计最多修14学分"
    limits = session_limits(text, {})
    assert limit_statement(text, limits)
    assert not limit_statement(text + "，请生成候选", limits)
