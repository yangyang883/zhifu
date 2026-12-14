"""Opt-in, self-reported academic hints. No authority over records or actions."""
import json
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from ai import errors
from .db.migration_runner import apply_migration
from .db.repository import CurriculumRepository

Kind = Literal["goal","strengths","difficulties","interest","method","category","credits"]


class Hint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Kind
    quote: str = Field(min_length=1, max_length=72)
    operation: Literal["set","delete"]
    confidence: float = Field(ge=0,le=1)


class Decision(BaseModel):
    changes: list[Hint] = Field(max_length=7)
    relevant: list[Kind] = Field(max_length=7)


def migrate(db):
    apply_migration(db, 16, "academic_hints", """
    CREATE TABLE hint_settings(student TEXT PRIMARY KEY REFERENCES students(student_id),
        enabled INTEGER NOT NULL, revision INTEGER NOT NULL);
    CREATE TABLE academic_hints(id TEXT PRIMARY KEY, student TEXT NOT NULL REFERENCES students(student_id),
        curriculum INTEGER NOT NULL REFERENCES curricula(id), kind TEXT NOT NULL, value TEXT NOT NULL,
        source_turn TEXT NOT NULL, confidence REAL NOT NULL, version INTEGER NOT NULL,
        status TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, updated TEXT DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(student,curriculum,kind,version));
    CREATE UNIQUE INDEX active_hint ON academic_hints(student,curriculum,kind) WHERE status='active';
    """)


def read(db, student, fk):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='hint_settings'").fetchone():
        return None
    setting = db.execute("SELECT enabled,revision FROM hint_settings WHERE student=?", (student,)).fetchone()
    if not setting:
        return None
    rows = db.execute("""SELECT kind,value,version,updated FROM academic_hints
        WHERE student=? AND curriculum=? AND status='active' ORDER BY updated DESC""", (student,fk))
    return dict(enabled=bool(setting[0]),revision=setting[1],items=[dict(r) for r in rows])


def apply(db, student, fk, revision, changes, source):
    if not changes:
        return
    if not db.execute("UPDATE hint_settings SET revision=revision+1 WHERE student=? AND revision=? AND enabled=1",
                      (student,revision)).rowcount:
        raise ValueError("Stale memory settings")
    for kind,(value,confidence) in changes.items():
        args = (student,fk,kind)
        if not value:
            db.execute("""UPDATE academic_hints SET status='deleted',value='',updated=CURRENT_TIMESTAMP
                       WHERE student=? AND curriculum=? AND kind=?""",args)
            continue
        old = db.execute("""SELECT value,version FROM academic_hints WHERE student=? AND curriculum=?
                         AND kind=? ORDER BY version DESC LIMIT 1""",args).fetchone()
        if old and old[0].casefold() == value.casefold():
            continue
        db.execute("""UPDATE academic_hints SET status='superseded',updated=CURRENT_TIMESTAMP
                   WHERE student=? AND curriculum=? AND kind=? AND status='active'""",args)
        db.execute("""INSERT INTO academic_hints(id,student,curriculum,kind,value,source_turn,confidence,version,status)
                   VALUES(?,?,?,?,?,?,?,?,'active')""",(uuid4().hex,*args,value,source,confidence,old[1]+1 if old else 1))


def safe_value(kind, text):
    if re.search(r"[@<>\n]|\d{6}|身份证|电话|住址|密码|病史|诊断|残疾|抑郁|宗教|政治|收入|家庭|成绩|绩点|挂科|通过了|假设|如果|本学期|下学期|暂时|可能|考虑中",text):
        return ""
    if kind == "credits":
        m = re.fullmatch(r"(?:每学期)?(?:尽量|修|选|大约|希望|倾向|约|想修|控制在|是|为|目标)*\s*(\d{1,2})\s*学分(?:左右)?",text)
        return m[1]+"学分" if m and 0<int(m[1])<=40 else ""
    return text.strip()


def prepare(db, provider, context, message):
    if not context.curriculum or not db.execute("SELECT 1 FROM sqlite_master WHERE name='hint_settings'").fetchone():
        return None
    fk = CurriculumRepository(db)._require(context.curriculum)
    view = read(db,context.student_id,fk)
    if not view or not view["enabled"]:
        return view
    values = {i["kind"]:i["value"] for i in view["items"]}
    changes = {}
    try:
        result = provider.chat_json([{"role":"system","content":(
            '仅处理当前用户本人明确稳定的学业自述。输出JSON {"changes":[{"kind":"goal","quote":"原文连续短语","operation":"set","confidence":0.99}],"relevant":["goal"]}。'
            '类别仅限 goal职业升学发展目标、strengths能力、difficulties学习困难、interest兴趣、method学习方式、category课程类别偏好、credits长期每学期软目标。'
            'quote必须逐字摘录最短有意义片段，学分只摘数字和学分。明确改变目标才覆盖，语义相同不重复。明确删除用delete且摘录删除指令。'
            '禁止保存敏感信息、课程记录、推测、引语、探索、假设、模拟、单学期、硬约束和问题中的示例。没有变化用空数组。relevant只列回答需要的类别。')},
            {"role":"user","content":json.dumps({"current":message,"available_types":list(values)},ensure_ascii=False)}],
            request_id=context.request_id,timeout=9,max_tokens=480)
        decision = Decision.model_validate_json(result.content)
        for item in decision.changes:
            if item.confidence < .9 or item.quote not in message:
                continue
            if item.operation=="delete":
                if item.kind not in values or not re.search("删除|删掉|忘掉|忘记|停止使用|不要再用|不再使用",item.quote):
                    continue
                value = ""
            else:
                if re.search("假设|模拟|如果|暂时|不保存|别记|不要记|不要保存|下学期|本学期|探索|想了解",message):
                    continue
                value = safe_value(item.kind,item.quote)
                if not value or values.get(item.kind)==value:
                    continue
            changes[item.kind]=(value,item.confidence)
        selected = {k:v for k,v in values.items() if k in decision.relevant or k=="credits"}
    except (ValueError,errors.AIError):
        selected = {k:v for k,v in values.items() if k=="credits"}
    selected.update({k:v for k,(v,_) in changes.items()})
    return dict(enabled=True, revision=view["revision"],selected=selected,changes=changes)
