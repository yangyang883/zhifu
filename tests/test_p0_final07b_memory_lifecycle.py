"""FINAL-07B：个性化长期记忆完整生命周期的确定性回归。

不调用模型、不联网。覆盖自然语言 → 操作识别 → 对象定位 → 权限判定 →
真实状态 → 回答状态一致性的边界，以及 A-E 五类记忆的区分与删除后的
有效记忆/历史信息分离。
"""
import json
from time import monotonic
from types import SimpleNamespace

import pytest

from backend.app import native_runtime as nr
from backend.app import decision_state as ds
from backend.app.academic_memory import asserted, may_hold_self_report, safe_value
from backend.app.chat_context import ChatContextBuilder
from backend.app.contracts.v3 import Memory
from backend.app.db.connection import connect
from backend.app.db.migration_runner import migrate, migrate_conversation, migrate_memory_lifecycle
from backend.app.db.repository import MemoryRepository
from backend.app.db.seed_demo import seed_demo
from backend.app.db.transactions import transaction
from backend.app.memory.service import MemoryService


class _Reply:
    def __init__(self, out):
        self.content = json.dumps(out, ensure_ascii=False)


class _Provider:
    """Any model call on a gated memory turn is a regression."""
    def __init__(self, out=None):
        self.out = out or {"deliverable": "advice"}
        self.calls = []

    def chat_json(self, messages, **kwargs):
        self.calls.append(kwargs.get("stage"))
        return _Reply(self.out)


def decide(message, out=None, trace=None, **kwargs):
    provider = _Provider(out)
    trace = {} if trace is None else trace
    need, _ = nr.evidence_decision(provider, message, [], "offline", monotonic() + 100,
                                   trace=trace, **kwargs)
    return need, trace, provider


# ---------- 1. FINAL-06 三个失败原句的离线复现 ----------
@pytest.mark.parametrize("message,operation,subject,formal", [
    ("这条要长期保留：给我建议时先摆具体例子再讲理论，正式存成长期偏好吧。", "add", "preference", True),
    ("正式改一下：长期目标换成精算与风险建模，之前保险科技那个不要了。", "update", "goal", False),
    ("先把『先摆例子再讲理论』这条长期偏好删掉，再按我现在的情况给一句选课建议，别用那条旧偏好。",
     "delete", "preference", True),
])
def test_final06_memory_failures_have_their_own_task_class(message, operation, subject, formal):
    request = ds.memory_contract(message)
    assert (request.operation, request.subject, request.formal) == (operation, subject, formal)
    assert request.ambiguous is False
    need, trace, provider = decide(message)
    assert provider.calls == []                 # 不交给任务分类模型
    assert need.deliverable == "advice" and need.first_tool is None
    assert trace["memoryOperation"] == operation and trace["memorySubject"] == subject
    assert trace["task"] == "memory_operation"


def test_target_change_does_not_reuse_previous_recommendation_object():
    """「之前…不要了」是目标修改，不得被 followup_on_prior 判成课程替换。"""
    message = "正式改一下：长期目标换成精算与风险建模，之前保险科技那个不要了。"
    assert ds.memory_contract(message).operation == "update"
    assert nr.memory_contract(message).subject == "goal"
    assert not ds.leaves_scenario(message)
    with open(nr.__file__, encoding="utf-8") as f:
        code = f.read()
    assert "and not memory_gated" in code          # 推荐对象复用被记忆门禁挡住


# ---------- 2. 泛化：不同措辞的正式保存 / 修改 / 删除 / 清空 ----------
@pytest.mark.parametrize("message", [
    "这条要长期保留：给我建议时先摆具体例子再讲理论，正式存成长期偏好吧。",
    "请把每学期尽量修 12 学分设成长期偏好，长期保留。",
    "以后选课优先专业课程这一点，帮我存成正式长期偏好。",
    "长期偏好：每学期控制在 14 学分左右，请保存下来。",
    "我长期倾向于每学期 10 学分，正式登记成偏好吧。",
])
def test_formal_save_wording_is_general_not_sentence_specific(message):
    request = ds.memory_contract(message)
    assert request.operation == "add" and request.subject == "preference" and request.formal
    assert ds.formal_save_request(message)
    assert nr.explicit_preference_save(message)
    assert not ds.personal_memory_save(message)
    need, trace, provider = decide(message)
    assert provider.calls == [] and need.deliverable == "advice"
    assert trace["decisionBasis"] == "明确请求保存长期偏好"


@pytest.mark.parametrize("message,operation,subject", [
    ("把长期目标改成医疗信息化，之前那个方向不要了。", "update", "goal"),
    ("我的职业目标换成供应链分析，正式更新一下。", "update", "goal"),
    ("以后想做精算与风险建模，把原来的目标替换掉。", "update", "goal"),
    ("长期目标调整为数据合规方向。", "update", "goal"),
])
def test_target_update_is_not_course_replacement(message, operation, subject):
    request = ds.memory_contract(message)
    assert request.operation == operation and request.subject == subject
    assert not request.formal
    need, trace, provider = decide(message)
    assert provider.calls == [] and need.deliverable == "advice"
    assert trace["decision"] == "none"


@pytest.mark.parametrize("message", [
    "把『每学期 12 学分』这条长期偏好删掉。",
    "删除我已经确认的长期偏好，就是那个学分软目标。",
    "「避开早八」这条长期偏好请忘掉。",
])
def test_delete_formal_preference_is_not_consultation(message):
    request = ds.memory_contract(message)
    assert request.operation == "delete" and request.subject == "preference"
    assert request.formal and not request.ambiguous
    need, trace, provider = decide(message)
    assert provider.calls == [] and need.deliverable == "advice"
    assert trace["memoryOperation"] == "delete"


@pytest.mark.parametrize("message", [
    "把关于学习习惯的记忆都清空。",
    "清空这一类别的自动记忆。",
])
def test_clear_category_targets_the_category(message):
    request = ds.memory_contract(message)
    assert request.operation == "clear" and not request.ambiguous
    assert may_hold_self_report(message)       # 清空指令必须能到达结构化提取


# ---------- 3. A-E 五类记忆的边界 ----------
@pytest.mark.parametrize("message", [
    "我以后想做保险科技方向的数据分析，写代码还行，但统计推断一直不太扎实。",
    "请记住我以后想做数字文化遗产方向。",
    "我习惯把学习任务集中到周末，这一点也记下来。",
])
def test_type_a_personal_self_report_stays_automatic_memory(message):
    request = ds.memory_contract(message)
    # 自然陈述由 opt-in 自动记忆承载；明确「记住」的自述是 A 类新增，两者都不走正式授权。
    assert request.operation in {"add", "none"} and not request.formal
    assert may_hold_self_report(message)
    assert not ds.formal_save_request(message)
    assert not nr.explicit_preference_save(message)


@pytest.mark.parametrize("message", [
    "本学期时间紧，最多只能修 12 学分，先按这个条件帮我看看选课节奏。",
    "仅本次按 10 学分以内分析，不要保存。",
    "这学期的临时上限先按这个算。",
])
def test_type_c_temporary_condition_never_becomes_formal_preference(message):
    request = ds.memory_contract(message)
    assert request.operation in {"explore", "revoke_temporary", "none", "refuse"}
    assert not request.formal
    assert not ds.formal_save_request(message)
    assert not nr.explicit_preference_save(message)


@pytest.mark.parametrize("message", [
    "纯粹假设一下，假如我改去高校做科研，刚才的建议会怎么变？只是假设，别更新档案。",
    "假设以后我喜欢早课，请记住",
    "如果以后转向人工智能算法研究，需要补哪些能力？",
])
def test_type_d_hypothetical_never_writes_long_term_goal(message):
    request = ds.memory_contract(message)
    assert request.operation in {"explore", "revoke_temporary"}
    assert not request.formal
    assert not nr.explicit_preference_save(message)
    assert not ds.personal_memory_save(message)


@pytest.mark.parametrize("message", [
    "系统推断我适合偏理论的方向，请记住这个结论。",
    "根据你的分析，我大概适合做风控建模，记下来吧。",
])
def test_type_e_model_inference_is_not_persisted_as_stated_fact(message):
    assert not nr.explicit_preference_save(message)
    assert not ds.formal_save_request(message)
    # 结构化提取只接受稳定的逐字原文自述，推测/不确定措辞不作为本人明确自述
    assert not asserted("goal", "大概适合做风控建模",
                        "根据你的分析，我大概适合做风控建模，记下来吧。")


@pytest.mark.parametrize("message,operation", [
    ("长期偏好保持不变，按原来的算就行。", "unchanged"),
    ("我的长期偏好照旧，不要再生成新增提案。", "unchanged"),
    ("你还记得我让你记住的长期偏好吗？", "read"),
    ("不要记住我的目标。", "refuse"),
    ("撤销刚才那个临时限制，按原来的算。", "revoke_temporary"),
])
def test_read_unchanged_refuse_revoke_produce_no_write(message, operation):
    request = ds.memory_contract(message)
    assert request.operation == operation
    assert not nr.explicit_preference_save(message)
    assert not ds.personal_memory_save(message)


def test_reference_to_saved_preference_is_not_a_new_save():
    for message in ("请按我保存的长期偏好重新推荐课程。", "回顾一下我已保存路线，说说下一步。",
                    "按之前记下的偏好，再算一版方案。"):
        assert not ds.formal_save_request(message)
        assert not nr.explicit_preference_save(message)
        assert ds.memory_contract(message).formal is False


def test_unchanged_without_other_business_action_stays_advice():
    """FINAL-07B C6 复现：「保持不变」不得凭空生成推荐或新增提案。"""
    message = "长期偏好保持不变，还是按原来的节奏来。"
    assert ds.memory_contract(message).operation == "unchanged"
    need, trace, provider = decide(message)
    assert provider.calls == [] and need.deliverable == "advice" and need.first_tool is None
    assert trace["decisionBasis"] == "保持长期偏好不变，不生成新增操作"
    # 复合轮次里的真实求解动作仍归 Planner，不被状态确认吞掉
    need2, trace2, provider2 = decide("取消刚才的学分上限，长期偏好不变，再算一版方案。",
                                      out={"deliverable": "semester", "action_quote": "再算一版方案"})
    assert provider2.calls and need2.first_tool == "plan_semester"


def test_ambiguous_object_requires_minimal_clarification():
    assert ds.memory_contract("删掉吧").ambiguous
    assert ds.memory_contract("改一下那个设置").ambiguous
    assert not ds.memory_contract("把『先摆例子再讲理论』这条长期偏好删掉。").ambiguous
    assert not ds.memory_contract("长期目标换成精算与风险建模。").ambiguous


# ---------- 4. 回答与真实状态一致 ----------
def test_no_write_receipt_never_claims_saved_or_deleted():
    saved = "正式存成长期偏好吧，把每学期 12 学分写成长期偏好。"
    deleted = "把『每学期 12 学分』这条长期偏好删掉。"
    assert "没有变化" in nr.memory_status_note(saved, {}, None)
    assert "没有取得删除回执" in nr.memory_status_note(deleted, {}, None)
    assert nr.memory_status_note(saved, {}, {"proposal": "MEMORY_CANDIDATE"}) == ""
    assert nr.memory_status_note(deleted, {}, {"proposal": "DELETE_MEMORY"}) == ""
    assert nr.memory_status_note(deleted, {"goal": ("", 0.99)}, None) == ""
    assert nr.memory_status_note("随便聊聊我的情况", {}, None) == ""


def test_status_note_only_applies_to_memory_turns():
    for message in ("推荐两门课", "这学期最多修 12 学分", "帮我规划下学期方案"):
        assert nr.memory_status_note(message, {}, None) == ""


# ---------- 5. 持久化层：去重、删除后不再消费、历史保留 ----------
@pytest.fixture
def database(tmp_path):
    path = tmp_path / "final07b.sqlite"
    with connect(path) as db:
        migrate(db, demo=True)
        migrate_conversation(db)
        seed_demo(db)
        assert migrate_memory_lifecycle(db)
    return path


def preferences(db):
    ctx = ChatContextBuilder(db).build(trusted_student_id="sim-a", session_id="sim-s1",
                                       request_id="readback")
    return [(item.key, item.params) for item in ctx.effective_state if item.scope == "long_term"]


def add_memory(db, identifier, value, *, simulated=False):
    with transaction(db, immediate=True):
        MemoryRepository(db).add("sim-a", "sim-s1", Memory(
            memory_id=identifier, student_id="sim-a", category="long_term",
            content=json.dumps({"key": "target_credits", "params": {"value": value}}),
            status="pending", source="user", created_at="2026-01-01T00:00:00Z",
        ), simulated=simulated)


def test_repeated_authorization_does_not_duplicate_write(database):
    with connect(database) as db:
        add_memory(db, "mem-1", 12, simulated=True)
        # 同一结构化偏好再次入库由 persist_candidates 的内容去重挡住
        classification = SimpleNamespace(
            status="CLASSIFIED",
            candidates=[SimpleNamespace(memory=Memory(
                memory_id="mem-2", student_id="sim-a", category="long_term",
                content=json.dumps({"key": "target_credits", "params": {"value": 12}}),
                status="pending", source="user", created_at="2026-01-01T00:00:00Z"),
                session_id="sim-s1", reason="EXPLICIT_LONG_TERM_PENDING", simulated=True)])
        ctx = ChatContextBuilder(db).build(trusted_student_id="sim-a", session_id="sim-s1",
                                           request_id="dup")
        assert MemoryService(db).persist_candidates(ctx, classification) == 0
        assert not db.execute("SELECT 1 FROM student_memory WHERE memory_id='mem-2'").fetchone()


def test_delete_keeps_history_but_removes_effective_preference(database):
    with connect(database) as db:
        add_memory(db, "mem-1", 12)
        with transaction(db, immediate=True):
            db.execute("UPDATE student_memory SET status='confirmed', revision=revision+1 "
                       "WHERE memory_id='mem-1'")
        assert preferences(db) == [("target_credits", {"value": 12})]
        with transaction(db, immediate=True):
            db.execute("UPDATE student_memory SET status='deleted', revision=revision+1 "
                       "WHERE memory_id='mem-1'")
        assert preferences(db) == []
        assert MemoryService(db).effective_preferences(
            ChatContextBuilder(db).build(trusted_student_id="sim-a", session_id="sim-s1",
                                         request_id="after")) == ()
        rows = db.execute("SELECT status,content FROM student_memory WHERE memory_id='mem-1'").fetchall()
        assert len(rows) == 1 and rows[0]["status"] == "deleted"   # 历史行保留


def test_hint_delete_retires_equivalent_statement_in_other_kinds():
    """academic_memory.apply 删除某类时，同义的别名行也必须失效（防止旧偏好复活）。"""
    assert not safe_value("goal", "假设我以后做科研")
    assert not safe_value("goal", "本学期想修 12 学分")
    assert may_hold_self_report("把关于学习习惯的记忆都清空。")


def test_real_business_boundary_unchanged():
    """记忆门禁不得吞掉推荐/规划/目录等真实业务判定。"""
    cases = [
        ({"operation": "recommend_courses", "count": 3},
         "我打算往工业软件平台方向走，从本专业里挑几门真正对口的课。", "recommend_courses"),
        ({"deliverable": "semester", "action_quote": "再算一版方案"},
         "取消刚才的学分上限，长期偏好不变，再算一版方案。", "plan_semester"),
    ]
    for out, message, tool in cases:
        need, _, provider = decide(message, out=out)
        assert need.first_tool == tool
        assert provider.calls and provider.calls[0] == "task_decision"
