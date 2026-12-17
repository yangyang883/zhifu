"""P0-FINAL-02：自动长期学业记忆与学生画像可靠性的针对性离线回归。

不请求模型、不改产品数据库：每个用例在 tmp_path 用正式初始化机制构造干净底座并清空个人表，
只调用确定性产品函数与授权入口对应的存储函数，覆盖八类失效环节与完整生命周期。
"""
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from time import monotonic

import pytest

from backend.app import academic_memory as hints
from backend.app import decision_state as ds
from backend.app import native_runtime as nr
from backend.app.contracts.v3 import CurriculumKey
from backend.app.intent_gateway import credit_preference_intent

ROOT = Path(__file__).resolve().parents[1]
KEY = CurriculumKey(cohort=2024, major_code="080910T+020303", program_track="none",
                    curriculum_id="uibe-2024-080910T+020303-none", curriculum_version="1")
OTHER = CurriculumKey(cohort=2024, major_code="030101T+080910T", program_track="none",
                      curriculum_id="uibe-2024-030101T+080910T-none", curriculum_version="1")
STU, STU2 = "local-2481a5a66b210180", "local-a21360a80ae017c2"
PERSONAL_TABLES = ("chat_sessions", "chat_turn_state", "course_records", "student_memory",
                   "plan_versions", "personal_course_records", "personal_profiles",
                   "personal_plan_drafts", "personal_pathways", "personal_course_intake",
                   "record_declarations", "academic_hints", "hint_settings", "session_board",
                   "planner_candidates", "formal_action_receipts", "formal_plan_snapshots",
                   "memory_action_receipts")


@pytest.fixture
def db(tmp_path):
    """在临时目录用正式初始化机制构造底座，不依赖开发者本机数据库。"""
    from backend.app.business_http import initialize_dev
    path = tmp_path / "mem.sqlite"
    initialize_dev(path, phase2=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    for table in PERSONAL_TABLES:
        con.execute(f"DELETE FROM {table}")
    con.execute("UPDATE students SET state_version=0")
    con.commit()
    yield con
    con.close()


class Result:
    def __init__(self, obj): self.content = json.dumps(obj, ensure_ascii=False)


class Fake:
    def __init__(self, decision=None): self.decision = decision or {}; self.calls = 0
    def chat_json(self, messages, **kwargs):
        self.calls += 1
        return Result(self.decision)


class Ctx:
    def __init__(self, student=STU, key=KEY):
        self.curriculum = key
        self.student_id = student
        self.session_id = "reg-session"
        self.request_id = "reg-request"


def dec(**fields):
    body = {k: None for k in ("goal", "strengths", "difficulties", "interest", "method", "category", "credits")}
    body.update(fields)
    body["relevant"] = [k for k, v in fields.items() if v]
    return body


def ev(quote, operation="set"):
    return {"quote": quote, "operation": operation, "confidence": 0.99}


def fk(con, key=KEY):
    return con.execute("SELECT id FROM curricula WHERE curriculum_id=?", (key.curriculum_id,)).fetchone()[0]


def active(con, student=STU, key=KEY):
    return {r["kind"]: r["value"] for r in con.execute(
        "SELECT kind,value FROM academic_hints WHERE student=? AND curriculum=? AND status='active'",
        (student, fk(con, key)))}


# ---------------------------------------------------------------- 一、操作语义区分
@pytest.mark.parametrize("text,personal,formal", [
    ("我以后想做合规科技，把法律规则和数据分析接起来，请把我这个目标记住。", True, False),
    ("我习惯把学习任务集中到周末，平时零散时间很少，这一点也记下来。", True, False),
    ("请记住我以后想做数字文化遗产方向。", True, False),
    ("帮我保存一下我比较擅长空间数据可视化。", True, False),
    ("记住我的长期偏好，每学期尽量修 16 学分。", False, True),
    ("我长期偏好每学期尽量修 16 学分。", False, False),
    ("不要记住我的目标。", False, False),
    ("还记得我说过什么吗？", False, False),
    ("纯粹假想一下，要是我转去做知识产权诉讼，能力侧重会差在哪？", False, False),
    ("本学期时间紧，最多只能修 12 学分，先按这个条件帮我看看选课节奏。", False, False),
])
def test_save_operations_are_distinct(text, personal, formal):
    assert ds.personal_memory_save(text) is personal
    assert ds.formal_preference_save(text) is formal


def test_explicit_preference_save_only_matches_formal_credit_preference():
    assert nr.explicit_preference_save("我以后想做合规科技，请把我这个目标记住。") is False
    assert nr.explicit_preference_save("我习惯把学习任务集中到周末，这一点也记下来。") is False
    assert nr.explicit_preference_save("记住我的长期偏好，每学期尽量修 16 学分。") is True


class Prov:
    model = "qwen-plus"
    prompt_version = "v"
    def model_copy(self, **kwargs): return self


def test_formal_credit_preference_intent_preserved():
    assert credit_preference_intent("记住我的长期偏好，每学期尽量修 16 学分。",
                                    SimpleNamespace(request_id="r"), Prov()) is not None
    assert credit_preference_intent("请把我这个目标记住。",
                                    SimpleNamespace(request_id="r"), Prov()) is None


def test_personal_save_does_not_start_confirmation_flow():
    """明确要求记住发展目标不得进入正式学分偏好确认流程，也不索要候选。"""
    msg = "我以后想做合规科技，把法律规则和数据分析接起来，请把我这个目标记住。"
    assert ds.memory_operation(msg) == "set"
    assert nr.semantic_need(msg, []) is None or nr.semantic_need(msg, []).first_tool is None
    assert not nr.explicit_preference_save(msg)
    source = (ROOT / "backend/app/native_runtime.py").read_text()
    assert "and not personal_memory_save(message)" in source
    assert "不得发起正式长期偏好确认或索要候选" in source


# ---------------------------------------------------------------- 二、画像真实性
@pytest.mark.parametrize("kind,quote,message,expected", [
    ("goal", "想做数字文化遗产方向", "想做数字文化遗产方向该选什么课", False),
    ("goal", "我以后想做数字文化遗产方向", "我以后想做数字文化遗产方向，请把我这个目标记住。", True),
    ("method", "把学习任务集中到周末", "我习惯把学习任务集中到周末，这一点也记下来。", True),
    ("goal", "改做量化方向", "假设我以后改做量化方向", False),
    ("method", "看视频自学", "这学期暂时看视频自学", False),
])
def test_asserted_only_user_own_stable_statements(kind, quote, message, expected):
    assert hints.asserted(kind, quote, message) is expected


def test_multi_clause_verbatim_quote_is_accepted():
    msg = ("我以后想做数字文化遗产方向，把古籍文本和数据分析接起来，请把我这个目标记住。"
           "我习惯把学习任务集中到周末，平时零散时间很少，这一点也记下来。")
    assert hints.asserted("goal", "以后想做数字文化遗产方向，把古籍文本和数据分析接起来", msg)
    assert hints.asserted("method", "习惯把学习任务集中到周末，平时零散时间很少", msg)
    # 咨询分句仍拒绝，不因为放宽连续分句而放行
    assert not hints.asserted("goal", "想做数字文化遗产方向", "想做数字文化遗产方向该选什么课")
    assert not hints.asserted("method", "这学期暂时看视频自学", "这学期暂时看视频自学")


def test_no_guess_or_consultation_becomes_memory(db):
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    m = hints.prepare(con, Fake(dec(goal=ev("我以后想做合规科技"))),
                      Ctx(), "请把我这个目标记住，顺便给点建议", extract=True)
    assert m["changes"] == {}


# ---------------------------------------------------------------- 三、完整生命周期
def test_memory_lifecycle_with_real_storage(db):
    con = db
    # 1) 未开启时 prepare 不读取、不写入
    assert hints.prepare(con, Fake(), Ctx(), "我以后想做数字文化遗产方向") is None
    assert hints.read(con, STU, fk(con)) is None
    # 2) 通过真实设置契约开启（等价 PUT /personal-workspace/memory）
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    assert hints.read(con, STU, fk(con))["enabled"] is True
    # 3) 自然陈述 + 明确记住，正常形成记忆，无需逐轮确认
    msg = ("我以后想做数字文化遗产方向，把古籍文本和数据分析接起来，请把我这个目标记住。"
           "我习惯把学习任务集中到周末，这一点也记下来。")
    m = hints.prepare(con, Fake(dec(goal=ev("我以后想做数字文化遗产方向"),
                                    method=ev("把学习任务集中到周末"))),
                      Ctx(), msg, extract=True)
    assert m["enabled"] and "goal" in m["changes"] and "method" in m["changes"]
    hints.apply(con, STU, fk(con), m["revision"], m["changes"], "r1")
    assert active(con).get("goal") == "我以后想做数字文化遗产方向"
    assert active(con).get("method") == "把学习任务集中到周末"
    # 4) 新会话读取有效画像（selected 含 goal）
    m2 = hints.prepare(con, Fake(dec()), Ctx(), "结合我的情况给点个人发展建议。", extract=True)
    assert m2["selected"]["goal"] == "我以后想做数字文化遗产方向"
    assert m2["changes"] == {}
    # 5) 修改：采用最新有效值
    m3 = hints.prepare(con, Fake(dec(goal=ev("改做博物馆数据策展"))),
                       Ctx(), "我后来决定改做博物馆数据策展方向的工作。", extract=True)
    hints.apply(con, STU, fk(con), m3["revision"], m3["changes"], "r2")
    assert active(con)["goal"] == "改做博物馆数据策展"
    assert con.execute("SELECT count(*) FROM academic_hints WHERE kind='goal' AND status='superseded'").fetchone()[0] == 1
    # 6) 删除后新会话不再消费，erased 阻止旧别名复活
    m4 = hints.prepare(con, Fake(dec(method={"quote": "忘掉我的学习方式偏好", "operation": "delete", "confidence": 0.99})),
                       Ctx(), "忘掉我的学习方式偏好。", extract=True)
    assert m4["changes"].get("method") == ("", 0.99)
    hints.apply(con, STU, fk(con), m4["revision"], m4["changes"], "r3")
    m5 = hints.prepare(con, Fake(dec()), Ctx(), "按我掌握的情况推荐几门课。", extract=True)
    assert "method" not in m5["selected"] and "method" in m5["erased"]
    assert m5["selected"]["goal"] == "改做博物馆数据策展"
    # 7) 关闭后不再读取、不再写入
    con.execute("UPDATE hint_settings SET enabled=0,revision=revision+1 WHERE student=?", (STU,))
    con.commit()
    off = hints.prepare(con, Fake(dec(goal=ev("改做别的方向"))), Ctx(), "我改做别的方向了。", extract=True)
    assert off["enabled"] is False and "selected" not in off and off.get("changes") in (None, {})


def test_scoped_to_student_and_curriculum(db):
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU2, 1, 1))
    con.commit()
    m = hints.prepare(con, Fake(dec(goal=ev("我以后想做数字文化遗产方向"))),
                      Ctx(), "我以后想做数字文化遗产方向，请记住。", extract=True)
    hints.apply(con, STU, fk(con), m["revision"], m["changes"], "r1")
    assert active(con, STU)["goal"] == "我以后想做数字文化遗产方向"
    assert active(con, STU2) == {}
    assert active(con, STU, OTHER) == {}
    other = hints.prepare(con, Fake(dec()), Ctx(key=OTHER), "结合我的情况给点建议。", extract=True)
    assert "goal" not in other["selected"]


def test_read_only_never_creates_memory(db):
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    for text in ("还记得我说过什么吗？", "按我掌握的情况给点个人发展建议。"):
        m = hints.prepare(con, Fake(dec(goal=ev("我以后想做数字文化遗产方向"))), Ctx(), text, extract=True)
        assert m["changes"] == {}
    assert active(con) == {}


def test_hypothetical_and_temporary_never_persist(db):
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    for text in ("假设我以后改做知识产权诉讼方向，需要补哪些能力？",
                 "这学期时间紧，最多只能修 12 学分，先按这个条件帮我看看选课节奏。"):
        m = hints.prepare(con, Fake(dec(goal=ev("改做知识产权诉讼方向"),
                                        method=ev("这学期时间紧"))), Ctx(), text, extract=True)
        assert m["changes"] == {}
    assert active(con) == {}


# ---------------------------------------------------------------- 四、第一轮决策能力无回退
def test_explicit_correction_is_not_a_hypothetical_continuation():
    """明确纠正真实目标不是「刚才那个假设」的延续，否则本轮记忆变更会被丢弃。"""
    correction = "我后来决定改做博物馆数据策展方向，把刚才那个目标更新一下。"
    assert ds.continues_scenario(correction) is False
    assert ds.leaves_scenario(correction) is False
    assert nr.evidenced_scope(correction) == "actual"
    for text in ("那按照这个假设重新推荐", "刚才那个假设再说一遍", "按这个假设的方向再算一版"):
        assert ds.continues_scenario(text) is True


def test_first_round_decision_ability_intact():
    assert ds.reoperation("改成上限 10 学分重新排一版") is True
    assert ds.degree_expression("我这学期能投入的时间比较碎") is True
    assert ds.consultation_intent("聊到这儿，把我告诉过你的个人情况整理一遍") is True
    assert nr.object_comparison("比较一下第 2 门和第 4 门，哪个更适合先学？") is True
    assert nr.evidenced_scope("改成上限 10 学分重新排一版") == "actual"
    need = nr.semantic_need("这学期我还要去实习，课时得压一压，改成上限 10 学分重新排一版。", [])
    assert need is not None and need.deliverable == "semester" and need.first_tool == "plan_semester"


def test_compound_self_report_keeps_automatic_memory_and_formal_flow_apart(db):
    """一轮内同时陈述目标、周末习惯与学分软目标，不得跨分句误判为正式偏好保存。"""
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    msg = ("我以后想做数字文化遗产方向，把古籍文本和数据分析接起来，请把我这个目标记住。"
           "我习惯把学习任务集中到周末，平时零散时间很少，这一点也记下来。"
           "我长期偏好每学期尽量修 16 学分。")
    assert ds.personal_memory_save(msg) is True
    assert ds.formal_preference_save(msg) is False
    assert nr.explicit_preference_save(msg) is False
    assert ds.temporary_scope(msg) is False
    provider = Fake(dec(goal=ev("我以后想做数字文化遗产方向"),
                        method=ev("把学习任务集中到周末"), credits=ev("16 学分")))
    m = hints.prepare(con, provider, Ctx(), msg, extract=True)
    assert provider.calls == 1  # 不得因跨句正则早退
    assert set(m["changes"]) == {"goal", "method", "credits"}
    hints.apply(con, STU, fk(con), m["revision"], m["changes"], "r1")
    assert active(con) == {"goal": "我以后想做数字文化遗产方向",
                           "method": "把学习任务集中到周末", "credits": "16学分"}
    assert con.execute("SELECT count(*) FROM student_memory").fetchone()[0] == 0


def test_formal_preference_turn_still_skips_automatic_extraction(db):
    con = db
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    provider = Fake(dec(credits=ev("16学分")))
    m = hints.prepare(con, provider, Ctx(), "记住我的长期偏好，每学期尽量修 16 学分。", extract=True)
    assert provider.calls == 0 and m["changes"] == {}
    assert ds.formal_preference_save("记住我的长期偏好，每学期尽量修 16 学分。") is True


def test_consistency_prompt_mentions_setting_and_no_silent_persist():
    source = (ROOT / "backend/app/native_runtime.py").read_text()
    assert "自动学业记忆当前未开启" in source
    assert "不要调用任何确认或提案工具" in source
    memory_source = (ROOT / "backend/app/academic_memory.py").read_text()
    assert "method承载学习方式、长期可用学习时间、周末或节奏类学习习惯" in memory_source
    assert "迷茫、纠结、没想好不是目标" in memory_source
