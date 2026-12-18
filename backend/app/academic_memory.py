"""Opt-in, self-reported academic hints. No authority over records or actions."""
import json
import logging
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from ai import errors
from .decision_state import memory_operation, temporary_scope, formal_preference_save
from ai.resolution import normalize_credits
from .db.migration_runner import apply_migration
from .db.repository import CurriculumRepository, StagedCurriculumRepository

log = logging.getLogger(__name__)

Kind = Literal["goal","strengths","difficulties","interest","method","category","credits"]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    quote: str = Field(min_length=1, max_length=72)
    operation: Literal["set","delete"]
    confidence: float = Field(ge=0,le=1)


class Decision(BaseModel):
    goal: Evidence | None
    strengths: Evidence | None
    difficulties: Evidence | None
    interest: Evidence | None
    method: Evidence | None
    category: Evidence | None
    credits: Evidence | None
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
            # Deleting a hint also retires equivalent verbatim statements saved
            # under another kind, so the same preference cannot keep acting as an
            # older alias. Values are kept in the version row for auditability.
            removed = db.execute("""SELECT value FROM academic_hints WHERE student=? AND curriculum=?
                       AND kind=? AND status='active'""",args).fetchone()
            if removed and removed[0]:
                for row in db.execute("""SELECT kind,value FROM academic_hints WHERE student=? AND curriculum=?
                        AND status='active' AND kind<>?""",args).fetchall():
                    if _same_statement(removed[0],row["value"]):
                        db.execute("""UPDATE academic_hints SET status='deleted',value='',updated=CURRENT_TIMESTAMP
                                   WHERE student=? AND curriculum=? AND kind=? AND status='active'""",
                                   (student,fk,row["kind"]))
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
    if re.search(r"[@<>\n]|\d{6}|身份证|电话|住址|密码|病史|诊断|残疾|抑郁|宗教|政治|收入|家庭|成绩|绩点|挂科|通过了"
                 r"|假设|如果|本学期|下学期|这学期|这次|本次|仅本次|临时|暂时|可能|考虑中",text):
        return ""
    if kind == "goal" and re.search(r"迷茫|纠结|困惑|没想好|没方向|不清楚|不知道|随便|无所谓|看情况|试试看", text):
        return ""
    if kind == "credits":
        text = normalize_credits(text)
        m = re.fullmatch(r"(?:每学期|平常|平时)?(?:尽量|修|选|大约|希望|倾向|约|想修|控制在|是|为|目标)*\s*(\d{1,2}(?:\.\d+)?)\s*学分(?:左右)?",text)
        return m[1]+"学分" if m and 0<float(m[1])<=40 else ""
    return text.strip()


def asserted(kind, quote, message):
    """A verbatim span is necessary but may itself be an instruction or a question."""
    if not quote or quote not in message or re.search(r"[？?！!。；;\n]|https?://", quote):
        return False
    if re.search(r"假设|假如|倘若|模拟|如果|不保存|别记|不要记|不要保存|请勿|测试用|举例|替我|帮别人",message):
        return False
    # A stable self-report often spans several comma-separated clauses
    # ("以后想做X，把A和B接起来"). Require the verbatim quote to occupy one
    # contiguous run of clauses, then vet that whole run for consultation or
    # operation wording. Rejecting multi-clause quotes lost genuine statements.
    parts = [part.strip() for part in re.split(r"[。！；;，,、\n]", message) if part.strip()]
    fragments = [part.strip() for part in re.split(r"[。！；;，,、\n]", quote) if part.strip()]
    if not fragments:
        return False
    hits = [i for i, part in enumerate(parts) if fragments[0] in part]
    if len(hits) != 1:
        return False
    start, span = hits[0], 1
    for fragment in fragments[1:]:
        if start + span < len(parts) and fragment in parts[start + span]:
            span += 1
        else:
            return False
    if memory_operation(message) in {"read","refuse","temporary"}:
        return False
    clause = normalize_credits("，".join(parts[start:start+span]))
    # A guess or an inference handed back by the model is not a stable
    # first-person self-report, even when the quote is verbatim in the turn.
    if re.search(r"大概|也许|似乎|推测|推断|看起来|估计|说不准|说不定|按.{0,6}(?:分析|推断|判断)", clause):
        return False
    # A clause that asks for advice is a consultation, not a durable assertion,
    # even when it quotes the user's own earlier wording verbatim.
    if re.search(r"[?？]|暂时|临时|仅本次|本学期|下学期|这学期|这次|本次|探索|了解|能否|是否|怎么|多少|哪些|如何|帮我|请|生成|查询|自查|核对|计算|告诉我|删除|忘掉|不再"
                 r"|选什么|什么课|该怎么|怎么办|该选|能不能|要不要|如何选|给点建议|给些建议"
                 # "推荐" is also a noun modifier in a personal statement
                 # ("推荐系统开发"); only a request-shaped occurrence vetoes it.
                 r"|(?:帮我|请|给我|麻烦|能不能|能否|该|一下|哪些|几门|门课|课程|建议|方案)[^，,。；;]{0,8}推荐"
                 r"|^推荐|推荐(?:一下|几门|门|些|课程|方案|课)",clause):
        return False
    if re.search(r"不变|没变|未变|照旧|照常|原样|维持|继续保持|仍然?是", clause):
        return False
    if kind!="credits" and re.search(r"\d+(?:\.\d+)?\s*学分",clause):
        return False
    if kind=="credits":
        from ai.intent_schema import Scope
        from ai.resolution import HARD_CREDIT_MARKERS, scope_from_text
        # A no-change remark ("长期偏好不变") carries no new credit value and must
        # never be consumed as a fresh preference or cancel a requested re-solve.
        return (bool(re.search(r"\d{1,2}(?:\.\d+)?\s*学分", clause))
                and (scope_from_text(clause) == Scope.LONG_TERM or re.search("平常|平时|通常",clause) is not None)
                and not any(word in clause for word in HARD_CREDIT_MARKERS))
    return True


def _same_statement(left, right):
    """Verbatim containment between two saved study hints, never a semantic guess.

    Only a substantial shared span counts: short technical tokens may legitimately
    appear in several unrelated statements.
    """
    a = re.sub(r"\s+", "", left or "").casefold()
    b = re.sub(r"\s+", "", right or "").casefold()
    return bool(a and b and min(len(a), len(b)) >= 8 and (a in b or b in a))


# Only a declarative clause can introduce a durable first-person fact. Questions
# and operation requests are already handled by the decision/tool path, so asking
# the extraction model on every turn with no statement is pure overhead.
# The markers below are unambiguous consultation/operation signals. Verbs such as
# 分析/推荐/选/排 are deliberately excluded: they also form ordinary noun phrases
# (数据分析、商业分析师、推荐系统、选课节奏) in genuine first-person statements.
_CONSULT_OR_TOOL = re.compile(
    r"[?？]|一下|哪|啥|什么|怎么|怎样|如何|多少|能否|是否|能不能|要不要|该选|选什么|想问|请教|"
    r"帮我|请|麻烦|查询|自查|核对|核实|计算|告诉我|列出|说明|解释|生成|"
    r"给我|挑|选|排|看看|说说|讲讲|聊聊|介绍|比较一下|做个比较|相比|探索|了解|吗|"
    r"不变|没变|未变|照旧|照常|原样|维持|继续保持")
# A verb-led clause ("推荐几门课") is a tool request; the same verb inside a
# first-person statement ("我想做推荐系统开发") is not.
_BARE_REQUEST = re.compile(
    r"^(?:请|帮我|给我|麻烦|顺便|顺带|再|另外)?\s*"
    r"(?:推荐|分析|选|排|了解|探索|介绍|挑|查询|列出|生成|核对|计算|比较|讲|说)")
_IMPERATIVE = re.compile(
    r"^(?:把|将|给|替|帮|请|按|用|以|去掉|移除|换成|换掉|替换|拿掉|删除|忘掉|清空|"
    r"重新|再|生成|求解|重算|推荐|分析|查询|核对|计算|列出|安排|比较|说明|解释|看看|说说|讲讲)")
_AMBIGUOUS_VERB = re.compile(r"推荐|分析|选|排|了解|探索|介绍|挑")
_FIRST_PERSON = re.compile(r"我|本人|自己|咱")
_STATEMENT_MARK = re.compile(
    r"想|喜欢|擅长|希望|打算|以后|将来|平时|通常|往往|更|最|对|能力|目标|职业|方向|"
    r"觉得|倾向|习惯|不错|还行|可以|感兴趣|偏好|比较|从事|做|学|是|有|会|准备|专注")
# Explicit memory / correction intent must always reach extraction, even when
# the same clause also contains a request word ("请记住我的目标").
_MEMORY_INTENT = re.compile(
    r"记住|记下来|记一下|记下|删掉|删除|忘掉|清空|清掉|清除|不再使用|停止使用|改做|改成|改为|换成")
_STALE_SCOPE = re.compile(
    r"假设|假如|倘若|模拟|如果|临时|暂时|本学期|下学期|这学期|仅本次|这次|本次|仅按")


def may_hold_self_report(message):
    """Generous pre-gate before the per-turn extraction model call.

    Keep the call whenever in doubt: a false positive costs one bounded call,
    a false negative would lose a genuine personal statement. State changes
    (settings, hints, revision) are always re-read from the database anyway.
    """
    parts = [p.strip() for p in re.split(r"[。！？?；;，,、\n]", message or "") if p.strip()]
    for part in parts:
        if _STALE_SCOPE.search(part) or len(part) < 3:
            continue
        if _MEMORY_INTENT.search(part):
            return True
        if _CONSULT_OR_TOOL.search(part):
            continue
        # An imperative without any first-person subject is an operation ask,
        # not a stable self-report ("把方案A里那门课去掉").
        if not _FIRST_PERSON.search(part) and _IMPERATIVE.search(part):
            continue
        if _AMBIGUOUS_VERB.search(part):
            # Keep the extraction call for a declarative first-person statement;
            # a verb-led imperative without such a statement is still a request.
            if not _FIRST_PERSON.search(part) and _BARE_REQUEST.search(part):
                continue
            if not (_FIRST_PERSON.search(part) and _STATEMENT_MARK.search(part)):
                continue
        return True
    return False


def prepare(db, provider, context, message, extract=True):
    if not context.curriculum or not db.execute("SELECT 1 FROM sqlite_master WHERE name='hint_settings'").fetchone():
        return None
    fk = CurriculumRepository(db)._require(context.curriculum)
    view = read(db,context.student_id,fk)
    if not view:
        return None
    erased = {r[0] for r in db.execute("""SELECT DISTINCT kind FROM academic_hints
        WHERE student=? AND curriculum=? AND status='deleted'""",(context.student_id,fk))}
    if not view["enabled"]:
        return dict(enabled=False, revision=view["revision"], erased=erased)
    values = {i["kind"]:i["value"] for i in view["items"]}
    from .decision_state import exploration
    if (not extract or exploration(message) or temporary_scope(message)
            or memory_operation(message) in {"read","refuse","temporary","unchanged"}
            or formal_preference_save(message)):
        return dict(enabled=True, revision=view["revision"], selected=values, stored=values,
                    changes={}, erased=erased.difference(values))
    if not may_hold_self_report(message):
        log.info("memory_extract_skipped request=%s reason=no_statement", context.request_id)
        return dict(enabled=True, revision=view["revision"], selected=values, stored=values,
                    changes={}, erased=erased.difference(values))
    changes = {}
    try:
        result = provider.chat_json([{"role":"system","content":(
            '逐分句处理当前用户本人明确稳定的学业自述。一句话可包含多类，必须独立检查能力、困难、兴趣、目标和负担，不能只返回最后一个目标。直接自述的当前学习基础无需出现“长期”字样。输出JSON，先排除咨询和操作请求，只从第一人称陈述提取，用户要求推荐或查询不等于长期自述。七类独立字段必须全部返回，每个值为null或{"quote":"原文连续短语","operation":"set","confidence":0.99}。另有relevant数组。字段从左到右是 strengths,difficulties,interest,goal,method,category,credits。available_types只表示已经保存的类型，不限制本轮提取。'
            '不喜欢某类任务是兴趣取舍而非能力困难，不得写入difficulties，只有明确说做不到或有困难才写。'
            '把享受过程、偏好或成就感归为兴趣，不能同时据此认定能力。暂时情绪不入库。探索是否适合某方向或比较选项不能设为目标。'
            '类别仅限 goal职业升学发展目标、strengths能力、difficulties学习困难、interest兴趣、method学习方式、category课程类别偏好、credits长期每学期软目标。'
            'quote必须逐字摘录最短有意义片段，学分只摘数字和学分。每学期负担是长期软目标，即使同一消息的另一句要求生成具体某学期方案也保留它。明确改变目标才覆盖，语义相同不重复。明确删除用delete且摘录删除指令。'
            '明确删除用delete且摘录删除指令；要求清空某一类记忆时只对该类返回delete并摘录清空指令，其他类保持null。'
            '明确变更目标时只引用新目标，排除被否定的旧方向。禁止保存敏感信息、课程记录、推测、引语、探索、假设、模拟、单学期、硬约束和问题中的示例。没有变化时七项全部为null。relevant只列回答需要的类别。'
            '句末的「请记住」「记下来」「这一点也记下」是对前面本人自述的记忆要求，不是要排除该自述：仍须提取其中第一人称的稳定陈述。'
            'goal承载职业发展目标与升学方向；interest承载个人兴趣；strengths只记已经具备的能力；difficulties只记明确说做不到或吃力的薄弱能力；'
            'method承载学习方式、长期可用学习时间、周末或节奏类学习习惯；credits只承载长期每学期学分软目标，不承载时间习惯。'
            '七类已覆盖这些需求，不要为表达学习时间而新造字段，也不要把不相干的信息塞进credits或category。'
            '迷茫、纠结、没想好不是目标；「以后想做X」是目标不是兴趣，不要把目标短语同时摘成interest；'
            '感兴趣不等于已具备能力；助手举的例子、给过的建议、历史推断和系统绑定的学业档案都不是用户亲口自述。')},
            {"role":"user","content":json.dumps({"current":message,"available_types":list(values)},ensure_ascii=False)}],
            request_id=context.request_id,timeout=9,max_tokens=480,stage="memory_extraction")
        decision = Decision.model_validate_json(result.content)
        for kind in ("goal","strengths","difficulties","interest","method","category","credits"):
            item = getattr(decision,kind)
            if not item:
                continue
            if item.confidence < .9 or item.quote not in message:
                continue
            if item.operation=="delete":
                if re.search("不要删除|别删|如果|假设|模拟|如何|怎么|能否|不要忘|别忘",message) or kind not in values or not re.search("删除|删掉|忘掉|忘记|清空|清掉|清除|停止使用|不要再用|不再使用",item.quote):
                    continue
                value = ""
            else:
                if not asserted(kind, item.quote, message):
                    continue
                value = safe_value(kind,item.quote)
                if kind=="category":
                    catalog = StagedCurriculumRepository(db).payload(context.curriculum) or {}
                    if value not in {row.get("category") for row in catalog.get("courses",[])}:
                        continue
                if kind == "goal" and value and re.search("不做|放弃|不再|而不是|不是要|不想", value):
                    continue
                if kind=="goal" and value and values.get(kind):
                    # Keep the same target when only the framing differs.
                    old = values[kind]
                    if re.sub(r"^.{0,8}目标(?:是|为|改成了)", "", old) == re.sub(r"^.{0,8}目标(?:是|为|改成了)", "", value):
                        continue
                if not value or re.sub(r"\s+", "", values.get(kind, "")).casefold() == re.sub(r"\s+", "", value).casefold():
                    continue
            if kind == "difficulties" and value and re.search(r"不(?:太)?喜欢|不感兴趣|不想", value):
                continue
            if kind in {"interest","goal","category"} and value and any(
                    other in {"interest","goal","category"} and v and (value in v or v in value)
                    for other,(v,_) in changes.items()):
                continue
            if value and kind in {"category","interest"} and value in values.get("goal",""):
                continue
            # The same verbatim statement must not be persisted under two kinds.
            # A shorter, more specific span supersedes its longer paraphrase;
            # otherwise the already accepted change or stored hint wins.
            if value:
                overlaps = [other for other,(v,_) in changes.items()
                            if other != kind and v and _same_statement(value, v)]
                if overlaps:
                    span = len(re.sub(r"\s+", "", value))
                    broader = [other for other in overlaps
                               if span < len(re.sub(r"\s+", "", changes[other][0]))]
                    if broader:
                        for other in broader:
                            changes.pop(other, None)
                    else:
                        continue
                if any(other != kind and _same_statement(value, v) for other,v in values.items()):
                    continue
            changes[kind]=(value,item.confidence)
        # A deleted hint must not keep acting through an equivalent statement
        # saved under another kind (or through the older verbatim summary).
        for kind in [k for k,(v,_) in changes.items() if not v]:
            removed = values.get(kind)
            if not removed:
                continue
            for other, value in values.items():
                if other != kind and other not in changes and _same_statement(removed, value):
                    changes[other] = ("", 0.99)
        interest = changes.get("interest", ("",))[0]
        strength = changes.get("strengths", ("",))[0]
        if interest and strength and (strength in interest or interest in strength):
            changes.pop("strengths")
        selected = {k:v for k,v in values.items() if k in decision.relevant or k=="credits"}
    except (ValueError,errors.AIError):
        selected = {k:v for k,v in values.items() if k=="credits"}
    # A short follow-up may not repeat the topics that motivated it.
    selected.update({k:v for k,v in values.items() if k in {"strengths","interest","goal","difficulties","method"}})
    for kind, (value, _) in changes.items():
        if value:
            selected[kind] = value
        else:
            selected.pop(kind, None)
    erased.difference_update(values)
    erased.update(k for k,(v,_) in changes.items() if not v)
    return dict(enabled=True, revision=view["revision"],selected=selected,stored=values,changes=changes,erased=erased)
