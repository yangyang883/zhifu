"""FINAL-05 风险一：记忆提取前置门槛不得吞掉真实的第一人称自述。

覆盖职业名称、兴趣与能力自述中恰好含有咨询动词（分析/推荐/选/排）的情形；
同时确认普通咨询、纯查询、假设与否定表达不会被当成新的记忆陈述，且性能门槛
对明显咨询句仍然跳过模型调用。
"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.app import academic_memory as hints
from backend.app.business_http import initialize_dev
from backend.app.contracts.v3 import CurriculumKey

KEY = CurriculumKey(cohort=2024, major_code="080910T+020303", program_track="none",
                    curriculum_id="uibe-2024-080910T+020303-none", curriculum_version="1")
STU = "local-2481a5a66b210180"


class Result:
    def __init__(self, obj): self.content = json.dumps(obj, ensure_ascii=False)


class Fake:
    def __init__(self, decision=None): self.decision = decision or {}; self.calls = 0
    def chat_json(self, messages, **kwargs):
        self.calls += 1
        return Result(self.decision)


class Ctx:
    curriculum = KEY
    student_id = STU
    session_id = "reg-session"
    request_id = "reg-request"


def dec(**fields):
    body = {k: None for k in ("goal", "strengths", "difficulties", "interest", "method", "category", "credits")}
    body.update(fields)
    body["relevant"] = [k for k, v in fields.items() if v]
    return body


def ev(quote): return {"quote": quote, "operation": "set", "confidence": 0.99}


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "final05.sqlite"
    initialize_dev(path, phase2=True)
    import sqlite3
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    fk = con.execute("SELECT id FROM curricula WHERE curriculum_id=?", (KEY.curriculum_id,)).fetchone()[0]
    con.execute("INSERT INTO hint_settings VALUES (?,?,?)", (STU, 1, 1))
    con.commit()
    yield con
    con.close()


# 咨询动词出现在真实职业名称、兴趣及能力自述中，仍应到达提取模型。
@pytest.mark.parametrize("message,kind,quote", [
    ("我以后想从事数据分析。", "goal", "我以后想从事数据分析"),
    ("我的职业目标是商业分析师。", "goal", "我的职业目标是商业分析师"),
    ("我想做推荐系统开发。", "goal", "我想做推荐系统开发"),
    ("我的统计分析能力还不错。", "strengths", "我的统计分析能力还不错"),
    ("我对金融风险分析很感兴趣。", "interest", "我对金融风险分析很感兴趣"),
    ("我平时更喜欢在周末集中学习。", "method", "我平时更喜欢在周末集中学习"),
])
def test_consultation_verb_inside_self_report_is_not_filtered(message, kind, quote):
    assert hints.may_hold_self_report(message) is True
    assert hints.asserted(kind, quote, message) is True


@pytest.mark.parametrize("message", [
    "帮我分析一下我的学分情况",
    "推荐几门适合我的课",
    "分析一下我的学分情况",
    "请推荐一些课程",
    "查询一下数据结构课程",
    "给我比较一下两个方案",
    "还记得我说过什么吗？",
    "假设我想做数据分析",
    "这学期暂时看视频自学",
    "把方案A里学分最高的那门课去掉",
    "重新生成一版选课方案",
])
def test_consultation_and_hypothetical_still_skip_extraction_gate(message):
    assert hints.may_hold_self_report(message) is False


def test_negated_statement_still_reaches_extraction():
    assert hints.may_hold_self_report("我不想做推荐系统开发") is True
    assert hints.asserted("goal", "我不想做推荐系统开发", "我不想做推荐系统开发") is True


def test_self_report_reaches_model_and_consultation_still_skips_it(db):
    provider = Fake(dec(goal=ev("我以后想从事数据分析")))
    hints.prepare(db, provider, Ctx(), "我以后想从事数据分析。", extract=True)
    assert provider.calls == 1
    provider2 = Fake(dec(goal=ev("我以后想从事数据分析")))
    hints.prepare(db, provider2, Ctx(), "帮我分析一下我的学分情况", extract=True)
    assert provider2.calls == 0


def test_hypothetical_never_persists_through_prepare(db):
    provider = Fake(dec(goal=ev("要是我转去做知识产权诉讼")))
    m = hints.prepare(db, provider, Ctx(),
                      "纯粹假想一下，要是我转去做知识产权诉讼，能力侧重会差在哪？", extract=True)
    assert provider.calls == 0 and m["changes"] == {}
