"""可确定性核验的课程属性 / 学分 / 学生状态 / 证据归属校验（组员1 · D09）。

为什么要有这一层
================
D08 的 `ai/grounding.py` 只回答一个问题：**这个课程代码能不能出现在正文里**。
它按证据强度分三层（verified / reported / mentionable），三层之外的代码删句。
这套判据对付"编造代码"有效，但对真实模型暴露的另外三类问题无效：

1. **代码对、事实错**——代码确实来自本轮工具结果，挂在它后面的学分、课名、课程
   类别却是模型自己的。真实 Qwen 出现过的形态：引用一条 `search_rules` 的规则
   摘录（该摘录只支撑规则条文），却在同一句里断言"BDT210 是 3 学分必修"。
2. **模拟结果被升级成学籍记录**——`simulate_plan` 的候选课程、`credit_audit` 的
   模拟通过记录，被写成"你已通过 / 已修完"。这是组员3 定的 P0：模拟通过记录
   不能被描述为学生实际完成某门课程。
3. **合法编号错误关联**——编号本身在允许集合内（协议层不会拒绝），但被挂到它
   并不支撑的那半句事实上。

分工（组员3 的 D09 决策 2）
===========================
- **模型侧**：`ai/prompts/academic_agent.py` 负责"证据使用规范"——编号只挂在它
  直接支撑的那半句之后，一段多事实各自标注。
- **后端**：本模块负责**可确定性核验**的部分。判据只取工具结果里带
  `evidence.verification == "verified"` 的字段，**不靠扩大白名单**。

刻意不做的事
============
- 不猜。查不到的字段（`credits is None`、`category` 不含必修/选修字样、
  本轮没读学籍记录）一律**跳过**，不判违规。未知不等于假。
- 不改写句子内容。矛盾句删整句；只有"编号挂错、但事实本身已核验"的句子
  才删标记（组员3 的方案 a 针对的是**非法编号**，仍由协议层严格拒绝，不在此列）。
- 不做第二套知识服务：`LIMITATIONS` 列出的边界照旧报给集成方。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Mapping

# 与 grounding 保持同一套抽取口径；这里不 import 私有函数，避免耦合内部实现。
_COURSE_CODE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]{2,4}-?\d{3})(?![0-9A-Za-z_-])")
_TITLE = re.compile(r"《([^《》]{1,40})》")
_SENTENCE = re.compile(r"[^。！？\n]+[。！？\n]?")
_CREDIT = re.compile(r"(\d+(?:\.\d+)?)\s*个?\s*学分")
# `[[ID]]` 是本项目唯一的正文引用写法；ID 可能是 `1`，也可能是 `req-xxx:1`。
_REF_MARKER = re.compile(r"\[\[\s*([^\[\]]{1,64}?)\s*\]\]")
_REF_TAIL = re.compile(r"(\d+)\s*$")

#: 「已经完成学业动作」的断言。出现这些词并且对象是一门候选/模拟课程时，就是 P0。
#: 只收**过去时**写法："计划修完/打算修完"是将来，不能被当成完成记录。
COMPLETION_MARKERS = (
    "已修", "已通过", "已完成", "已修完", "已经修完", "已经完成", "修完了", "已经修过",
    "已结课", "已获得", "已拿到", "已取得", "取得了该课", "拿到了学分", "成绩为", "绩点为",
)

#: 学分、类别、先修这类只能由官方目录支撑的断言。用于判断编号是否挂错。
OFFICIAL_FACT_MARKERS = (
    "必修", "选修", "限选", "任选", "先修", "开课", "授课", "教师", "教室", "学时",
    "学分", "已修", "已通过", "成绩", "绩点", "毕业要求", "培养方案", "大纲", "学位",
)

#: 课程类别词。只有当工具结果里的类别字符串本身含这类字样时才做矛盾判定。
_CATEGORY_TERMS = ("必修", "选修", "限选", "任选")

#: 诚实说明"查不到/没拿到"的句子不删——删掉它等于把限制也抹掉。
_HONEST_LIMIT = re.compile(
    r"(无法|未能|不能|未|没有|无|缺)[^。；，]{0,10}(核实|确认|查到|查证|检索|记录|证据|依据|数据|返回|官方|获取)"
)


def _normalize(code: str) -> str:
    return code.upper().replace("-", "")


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", "", name or "")


def course_codes(text: str | None) -> set[str]:
    if not text:
        return set()
    return {_normalize(match.group(1)) for match in _COURSE_CODE.finditer(text)}


def course_titles(text: str | None) -> set[str]:
    if not text:
        return set()
    return {_norm_name(match.group(1)) for match in _TITLE.finditer(text)}


def _has(text: str, markers: Iterable[str]) -> bool:
    return any(marker in text for marker in markers)


@dataclass(frozen=True)
class CourseFact:
    """一条已核验的课程属性。`None` 表示本轮工具结果没给这个字段。"""

    code: str
    name: str = ""
    credits: float | None = None
    category: str | None = None


@dataclass(frozen=True)
class RefSupport:
    """某个证据编号**直接**支撑的内容。

    `codes` 为空表示这条证据是规则/条文摘录，不支撑任何单门课程的属性；
    它被用来断言某门课的学分、先修、开课时就是错误关联。
    """

    ref_id: int
    codes: frozenset[str] = frozenset()
    file: str = ""
    page: int = 0


@dataclass(frozen=True)
class TurnFacts:
    """本轮可核验的事实快照。全部字段只来自工具结果，不接受模型自述。"""

    courses: Mapping[str, CourseFact] = field(default_factory=dict)
    #: 官方核验通过（`source_type == "VERIFIED"`）的已通过课程。
    passed: frozenset[str] = frozenset()
    #: 用户自报、尚未核验的已通过课程。回显用户自己的话不算违规。
    declared: frozenset[str] = frozenset()
    in_progress: frozenset[str] = frozenset()
    #: 本轮是否真的读过学籍记录。没读过就不能断言"你没修过"。
    records_read: bool = False
    #: 学籍记录是否已读全（分页取尽）。只读到第一页就不能断言"记录里没有这门课"。
    records_complete: bool = False
    #: 模拟通过记录 / 方案候选课程：可以描述为候选，不得描述为已完成。
    simulated: frozenset[str] = frozenset()
    refs: Mapping[int, RefSupport] = field(default_factory=dict)


@dataclass(frozen=True)
class FactViolation:
    kind: str            # credit / name / category / status / simulated / citation
    code: str | None     # 涉及的课程代码（citation 为空）
    detail: str          # 违规说明或编号
    sentence: str        # 原始句子，便于复核
    action: str          # drop / strip_citation
    marker: str = ""     # strip_citation 时要移除的原始编号文本


@dataclass(frozen=True)
class FactReport:
    text: str
    violations: tuple[FactViolation, ...] = ()
    dropped_sentences: int = 0
    stripped_citations: tuple[str, ...] = ()
    caveat: str = ""

    @property
    def changed(self) -> bool:
        return bool(self.dropped_sentences or self.stripped_citations)

    @property
    def p0(self) -> bool:
        """是否触发组员3 定的 P0（模拟结果被当成学籍记录）。"""
        return any(item.kind == "simulated" for item in self.violations)


def ref_id(marker: str) -> int | None:
    """把 `[[1]]` / `[[req-abc:1]]` 还原成编号；还原不出来返回 None（交给协议层）。"""
    match = _REF_TAIL.search(marker.strip())
    return int(match.group(1)) if match else None


# --------------------------------------------------------------------- 四条判据


def _credit_conflict(sentence: str, facts: TurnFacts, codes: set[str]) -> FactViolation | None:
    """课程代码邻近的学分数字与已核验学分不符。

    判定顺序刻意保守：

    1. 只认**紧邻**代码的学分数字（代码前 14 个字符内），"本方案共 16 学分"这类
       总目标数字没有邻近代码，直接跳过；
    2. 数字等于同句各门课的合计（"共 8 学分"）时放行；
    3. 数字等于邻近代码的学分时放行；
    4. 其余情况判违规。

    任何一门课的工具结果缺学分时不判——未知不等于假。
    """
    known = {code: facts.courses[code].credits for code in codes
             if code in facts.courses and facts.courses[code].credits is not None}
    if not known:
        return None
    total = round(sum(known.values()), 2)
    for match in _CREDIT.finditer(sentence):
        number = float(match.group(1))
        window = sentence[max(0, match.start() - 14):match.start()]
        near = course_codes(window)
        near_known = {code: known[code] for code in near if code in known}
        if not near_known:
            continue
        if abs(number - total) < 0.01:
            continue
        if any(abs(number - value) < 0.01 for value in near_known.values()):
            continue
        code = sorted(near_known)[0]
        return FactViolation("credit", code,
                             f"{number:g} 学分与本轮工具结果（{near_known[code]:g}）不一致",
                             sentence, "drop")
    return None


def _name_conflict(sentence: str, facts: TurnFacts, codes: set[str]) -> FactViolation | None:
    """`《课名》` 与它相邻的课程代码在工具结果里对不上。

    只在整句只有一个课程代码时判定：多了就分不清书名号指的是哪一门，
    宁可放过也不误伤。
    """
    titles = course_titles(sentence)
    if len(codes) != 1 or not titles:
        return None
    code = next(iter(codes))
    row = facts.courses.get(code)
    if row is None or not row.name:
        return None
    if _norm_name(row.name) in titles:
        return None
    return FactViolation("name", code,
                         f"《{'》《'.join(sorted(titles))}》与本轮工具结果中的《{row.name}》不一致",
                         sentence, "drop")


def _category_conflict(sentence: str, facts: TurnFacts, codes: set[str]) -> FactViolation | None:
    """课程类别矛盾。

    **只判矛盾，不判未提及**：本校目录的类别字段是粗粒度值（"专业课程"），
    不含必修/选修字样，此时模型说"必修"只是未核验，不是错——跳过。
    """
    asserted = [term for term in _CATEGORY_TERMS if term in sentence]
    if not asserted or not codes:
        return None
    for code in sorted(codes):
        row = facts.courses.get(code)
        if row is None or not row.category:
            continue
        mentioned = [term for term in _CATEGORY_TERMS if term in row.category]
        if mentioned and not set(asserted) & set(mentioned):
            return FactViolation("category", code,
                                 f"正文写「{asserted[0]}」，工具结果为「{row.category}」",
                                 sentence, "drop")
    return None


def _status_conflict(sentence: str, facts: TurnFacts, codes: set[str]) -> FactViolation | None:
    """把候选/模拟课程说成已修，或把没修过的课说成已通过。

    P0（组员3 决策 3）：`simulated` 里的代码来自 `simulate_plan` 候选或模拟通过记录，
    无论本轮读没读学籍记录，都不得表述为学生实际完成。
    """
    if not _has(sentence, COMPLETION_MARKERS):
        return None

    def hit(code: str, kind: str, detail: str) -> FactViolation:
        return FactViolation(kind, code, detail, sentence, "drop")

    for code in sorted(codes):
        if code in facts.simulated:
            return hit(code, "simulated", "模拟/候选结果被表述为学生实际完成的课程")
        if code in facts.in_progress and _has(sentence, ("已通过", "已完成", "成绩为", "绩点为")):
            return hit(code, "status", "本轮学籍记录显示该课在修，不是已完成")
        if not facts.records_complete:
            # 只读到第一页时，`passed` 是子集，"不在集合里"不能证明没修过。
            continue
        if code in facts.passed or code in facts.declared or code not in facts.courses:
            continue
        return hit(code, "status", "本轮学籍记录里没有该课的已通过记录")
    return None


def _citation_conflicts(sentence: str, facts: TurnFacts, codes: set[str]) -> list[FactViolation]:
    """编号挂错：编号合法，但它直接支撑的内容不含这句断言的事实。

    处置是**删标记、不删句**：事实本身已被别的判据核验过，删句会带走正确内容；
    而删掉一个不支撑该事实的编号，不会掩盖任何编造（编造由代码/数字/状态判据兜）。
    只删挂错的那一个标记，同一句里挂对的编号保留。
    """
    markers = _REF_MARKER.findall(sentence)
    if not markers or not codes:
        # 句子没有点名课程（例如纯规则条文复述），编号归属不在本判据职责内。
        return []
    if not (_has(sentence, OFFICIAL_FACT_MARKERS) or _has(sentence, COMPLETION_MARKERS)):
        return []
    bad: list[FactViolation] = []
    for marker in markers:
        key = ref_id(marker)
        if key is None:
            continue
        support = facts.refs.get(key)
        if support is None:
            continue  # 协议层已负责拒绝越界编号，这里不重复处置
        if support.codes and codes & support.codes:
            continue
        detail = (f"编号 {key} 支撑 {sorted(support.codes)}，与句子里的课程不对应"
                  if support.codes else f"编号 {key} 是规则条文摘录，不支撑单门课程的属性")
        bad.append(FactViolation("citation", None, detail, sentence, "strip_citation", marker))
    return bad


_CHECKS = (_status_conflict, _credit_conflict, _name_conflict, _category_conflict)


def check_sentence(sentence: str, facts: TurnFacts) -> tuple[FactViolation | None, list[FactViolation]]:
    """返回 (删句违规, 要删的编号标记)。删句违规优先，命中后不再判编号。"""
    codes = course_codes(sentence)
    # 诚实说明"本轮查不到"的句子保留：删了它等于把限制也抹掉。
    if _HONEST_LIMIT.search(sentence):
        return None, []
    for check in _CHECKS:
        violation = check(sentence, facts, codes)
        if violation is not None:
            return violation, []
    return None, _citation_conflicts(sentence, facts, codes)


_CAVEAT_BY_KIND = {
    "credit": "本轮工具结果与正文里的学分不一致的说法已删除",
    "name": "正文课名与本轮工具结果不一致的说法已删除",
    "category": "正文课程类别与本轮工具结果不一致的说法已删除",
    "status": "正文与学籍记录不一致的完成情况已删除",
    "simulated": "模拟或候选课程不代表你已修过、已通过，相关表述已删除",
}


def revise(text: str, facts: TurnFacts) -> FactReport:
    """逐句核验并处理 `text`。

    处理粒度固定为「句」，与 `ground_answer` 一致：整段删除会把同段里正确的
    内容一起带走。返回的报告里 `violations` 保留原文，供日志与复核。
    """
    paragraphs = [part for part in re.split(r"\n{2,}", (text or "").strip()) if part.strip()]
    if not paragraphs:
        return FactReport("")

    kept_paragraphs: list[str] = []
    violations: list[FactViolation] = []
    stripped: set[str] = set()
    dropped = 0
    for part in paragraphs:
        kept: list[str] = []
        for sentence in _SENTENCE.findall(part):
            drop, strips = check_sentence(sentence, facts)
            if drop is not None:
                violations.append(drop)
                dropped += 1
                continue
            if strips:
                violations.extend(strips)
                cleaned = sentence
                for item in strips:
                    stripped.add(item.detail)
                    cleaned = re.sub(r"\[\[\s*" + re.escape(item.marker) + r"\s*\]\]", "", cleaned)
                cleaned = re.sub(r"[ \t]+([。！？，；])", r"\1", cleaned).replace("  ", " ")
                if cleaned.strip():
                    kept.append(cleaned)
                continue
            kept.append(sentence)
        body = "".join(kept).strip()
        if body:
            kept_paragraphs.append(body)

    return FactReport(
        text="\n\n".join(kept_paragraphs),
        violations=tuple(violations),
        dropped_sentences=dropped,
        stripped_citations=tuple(sorted(stripped)),
        caveat=_caveat(violations),
    )


def _caveat(violations: list[FactViolation]) -> str:
    kinds = [item.kind for item in violations if item.action == "drop"]
    notes: list[str] = []
    for kind in dict.fromkeys(kinds):
        note = _CAVEAT_BY_KIND.get(kind)
        if note and note not in notes:
            notes.append(note)
    if not notes:
        return ""
    return "（" + "；".join(notes) + "。需要的话我可以按官方目录重新核一遍。）"


#: 本模块覆盖不到的边界。交付时与原 `ai.grounding.LIMITATIONS` 一并报给集成方。
LIMITATIONS = (
    "语义等价改写：把「3 学分」写成「三学分」「两学分半」，正则只认阿拉伯数字。",
    "跨句拼接：把代码写在上一句、学分写在下一句，逐句判定看不到。",
    "类别未核验：目录只给「专业课程」这类粗粒度值时，正文写「必修」不判违规（未核验≠错）。",
    "课名无代码：不写代码、只写《某课程》并夹带本校断言，由 `ground_answer` 的标题判据处理。",
    "编号缺失：模型完全不标编号时，本模块无从判断归属，只能靠 `REVIEW_PROMPT`。",
)

__all__ = [
    "COMPLETION_MARKERS",
    "LIMITATIONS",
    "OFFICIAL_FACT_MARKERS",
    "CourseFact",
    "FactReport",
    "FactViolation",
    "RefSupport",
    "TurnFacts",
    "check_sentence",
    "course_codes",
    "course_titles",
    "ref_id",
    "revise",
]
