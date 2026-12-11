"""学业助手答案的接地闸门：区分「可以提到」与「可以作为官方事实」。

为什么需要它
============
`backend/app/academic_agent.py` 的答案由模型自由生成。`references` 与
`recommendations` 已有白名单，但**正文没有闸门**。真实证据
`artifacts/member1-agent-model/qwen-evidence.json` 的 `direct` 用例里，模型解释完
交叉验证后自行补了一句：

    如需结合你当前修读的《机器学习导论》（课程代码：CS428）……

`CS428` 不在本轮任何工具结果里，方案中也不存在——纯生成，`REVIEW_PROMPT` 也没拦住。

三层语义（本模块的核心）
========================
D07 版只判断"这个代码是否出现在授权集合里"，把用户原话、历史、工具结果混成一个
集合。这在语义上不成立：用户说过的代码可以作为**查询对象**，但不能当**官方事实依据**。
现在按证据强度分三层：

1. `verified_codes` —— 本轮工具返回、且该行自身证据状态为 `verified`。
   可以作为官方事实陈述（学分、必修、先修、开课…）。
2. `reported_codes` —— 本轮工具结果里出现过、但属于模拟/候选/目录未核验。
   可以描述"本轮结果是什么"（含学分合计），但不得表述为"官方/已核实/正式确认"。
3. `mentionable_codes` —— 只在用户原话或对话历史里出现过。
   可以回显、可以作为查询对象、可以在讨论里出现；**一旦与官方事实断言同句，删句**。

三层都不是的代码 = 幻觉，删句。

刻意不做的事
============
- 不改写保留的句子。删就是删，留下的文字逐字来自模型，便于事后比对。
- 不判断"学分数字对不对"、"课名对不对"。数字与中文课名的误报率太高，
  收益抵不过误伤；数字层面的幻觉由下面的限制清单显式记录，不在这里兜。
- 不做第二套知识服务。代码闸门解决不了的（见 `LIMITATIONS`）只记录，不补答。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Mapping

# 对外经济贸易大学课程代码形如 ACA101 / CMP330 / BDT211 / ECON101。
# 左边界只排字母数字下划线，是为了让 `catalog-CMP330` 这类证据编号里的代码也能抽出来；
# 右边界排字母数字，避免命中 ISO9001、GPT4、Python3、HTML5、B2B 这类
# "大写字母+数字"但不是课程代码的写法。
_COURSE_CODE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]{2,4}-?\d{3})(?![0-9A-Za-z_-])")

# 句末标点或换行作为一个切分点；保留标点本身，拼回去时不需要补。
_SENTENCE = re.compile(r"[^。！？；\n]+[。！？；]?|\n+")

# 《……》里的书名号内容。大学课程名、教材名、论文标题都用它，只能按上下文判定。
_TITLE = re.compile(r"《([^《》]{1,40})》")

# 培养方案键，形如 uibe-2024-080910T-none / uibe-2025-080910T-none。
_CURRICULUM = re.compile(r"(?<![A-Za-z0-9-])([a-z]{3,6}-\d{4}-\d{6}T-[a-z0-9]+)(?![A-Za-z0-9-])")

# 只有官方目录/学籍记录才能支撑的事实断言。出现在「仅可提及」的代码同句里就删句。
OFFICIAL_FACT_MARKERS = (
    "必修", "选修", "限选", "任选", "先修", "开课", "授课", "教师", "教室", "学时",
    "学分", "已修", "已通过", "成绩", "绩点", "挂科", "毕业要求", "培养方案", "大纲", "学位",
)

# 「本轮结果」类代码可以叙述结果，但不能升级成官方结论。
UPGRADE_MARKERS = ("官方", "已核实", "核实无误", "确认无误", "正式确认", "已批准", "权威")

# 课程名的「本校断言」语境。一般学科知识、教材推荐不带这些词，因此不会被判为幻觉。
LOCAL_CLAIM_MARKERS = (
    "本校", "我校", "培养方案", "方案里", "方案中", "必修", "开课", "先修",
    "已修", "已通过", "学分", "修读", "毕业要求", "这门课", "该课程",
)

# 诚实说明"查不到"的句子不能删——删掉它等于把限制也一起抹掉。
_LIMITATION = re.compile(
    r"(无法|未能|不能|未|没有|无|缺)[^。；，]{0,8}(核实|确认|查到|查证|检索|记录|证据|依据|数据|返回|官方)"
)

# 代码闸门覆盖不到的幻觉类型。不是"待办"，是能力边界，交付时逐条报给集成方。
LIMITATIONS = (
    "纯数字幻觉：学分、页码、分数线、排名等数字若无对应代码同句，无法判定真假。",
    "课名改写：把真实课程换成另一门真实课程的名字，代码仍在允许集合内时无法识别。",
    "一般学科知识错误：与本校无关的概念性陈述（如某种算法复杂度）不在闸门职责内。",
    "语气升级：把模拟结果说成「基本可以确定」，不含 UPGRADE_MARKERS 时无法判定。",
    "跨库同名课程：两个培养方案都有同一代码但课程内容不同，闸门只看代码不看归属。",
    "引用位置错误：[[ID]] 合法但被挂在它不支撑的事实上，需 REVIEW_PROMPT 复核。",
)


def _normalize(code: str) -> str:
    return code.upper().replace("-", "")


def _norm_name(name: str) -> str:
    return re.sub(r"\s+", "", name or "")


def course_codes(text: str | None) -> set[str]:
    """抽取文本里所有课程代码，归一成 `CMP330` 这种无连字符大写形式。"""
    if not text:
        return set()
    return {_normalize(match.group(1)) for match in _COURSE_CODE.finditer(text)}


def course_titles(text: str | None) -> set[str]:
    """抽取《……》里的名称，归一掉空白。用于识别无代码的课程幻觉。"""
    if not text:
        return set()
    return {_norm_name(match.group(1)) for match in _TITLE.finditer(text)}


def curriculum_ids(text: str | None) -> set[str]:
    """抽取文本里的培养方案键，用于识别跨方案引用。"""
    if not text:
        return set()
    return {match.group(1) for match in _CURRICULUM.finditer(text)}


def _has(text: str, markers: Iterable[str]) -> bool:
    return any(marker in text for marker in markers)


@dataclass(frozen=True)
class GroundedText:
    """接地结果。任一 `dropped_*` 非空就说明原文有内容被删。"""

    text: str
    dropped_codes: tuple[str, ...] = ()
    withheld_blocks: int = 0
    unverified_claims: tuple[str, ...] = ()
    cross_curriculum: tuple[str, ...] = ()
    hallucinated_titles: tuple[str, ...] = ()
    caveat: str = ""

    @property
    def changed(self) -> bool:
        return bool(self.dropped_codes or self.withheld_blocks)

    @property
    def truthful_drops(self) -> bool:
        """删掉的是「未核验却当官方事实说」或「跨方案引用」，需要给用户留限制说明。"""
        return bool(self.unverified_claims or self.cross_curriculum)


@dataclass(frozen=True)
class _Verdict:
    drop: bool = False
    code: str | None = None          # 触发删除的代码
    reason: str = ""                  # code / unverified / cross / title
    detail: str = ""                  # 标题或方案键


def _judge(
    sentence: str,
    verified: set[str],
    reported: set[str],
    mentionable: set[str],
    verified_names: set[str],
    mentionable_names: set[str],
    foreign_curricula: Mapping[str, str],
    current_curriculum: str | None,
) -> _Verdict:
    codes = course_codes(sentence)

    # 1) 幻觉代码：三层都不在。跨方案键优先归到 cross，便于集成方区分报告。
    unknown = codes - verified - reported - mentionable
    if unknown:
        for code in sorted(unknown):
            if code in foreign_curricula:
                return _Verdict(True, code, "cross", foreign_curricula[code])
        return _Verdict(True, sorted(unknown)[0], "code")

    # 2) 跨培养方案引用：正文点名了别的方案键。
    keys = curriculum_ids(sentence)
    if current_curriculum is not None and keys - {current_curriculum}:
        return _Verdict(True, None, "cross", sorted(keys - {current_curriculum})[0])
    if current_curriculum is None and keys - set(foreign_curricula):
        return _Verdict(True, None, "cross", sorted(keys)[0] if keys else "")

    # 3) 诚实说明「查不到」的句子保留，否则连限制一起删掉。
    if _LIMITATION.search(sentence):
        return _Verdict()

    # 4) 无代码课程名：只在「本校断言」语境里判定，一般学科知识与教材推荐不受影响。
    titles = course_titles(sentence)
    if titles and _has(sentence, LOCAL_CLAIM_MARKERS):
        bad = titles - verified_names - mentionable_names
        if bad:
            return _Verdict(True, None, "title", sorted(bad)[0])

    # 5) 仅可提及的代码 + 官方事实断言 = 把查询对象当事实依据，删句。
    only_mentioned = codes & mentionable - verified - reported
    if only_mentioned and _has(sentence, OFFICIAL_FACT_MARKERS):
        return _Verdict(True, sorted(only_mentioned)[0], "unverified")

    # 6) 本轮结果类代码不得升级成官方结论。
    only_reported = codes & reported - verified
    if only_reported and _has(sentence, UPGRADE_MARKERS):
        return _Verdict(True, sorted(only_reported)[0], "unverified")

    return _Verdict()


def ground_answer(
    text: str,
    *,
    verified_codes: Iterable[str] = (),
    reported_codes: Iterable[str] = (),
    mentionable_codes: Iterable[str] = (),
    verified_names: Iterable[str] = (),
    mentionable_names: Iterable[str] = (),
    foreign_codes: Mapping[str, str] | None = None,
    current_curriculum: str | None = None,
    allowed_codes: Iterable[str] | None = None,
) -> GroundedText:
    """按三层语义处理 `text`，逐句判定保留或删除。

    `allowed_codes` 是 D07 的单层签名，等价于 `verified_codes`，保留是为了不破坏
    既有调用与回归测试；新代码请用三层参数。

    处理粒度固定为「句」：整段删除会把同段里正确的内容一起带走，而真实答案
    通常是"正文 + 补充建议"两段、补充建议正是模型编代码的地方，按句删足够精确。
    """
    verified = {_normalize(code) for code in (set(verified_codes) | set(allowed_codes or ())) if code}
    reported = {_normalize(code) for code in reported_codes if code}
    mentionable = {_normalize(code) for code in mentionable_codes if code}
    v_names = {_norm_name(name) for name in verified_names if name}
    m_names = {_norm_name(name) for name in mentionable_names if name}
    foreign = {_normalize(code): str(key) for code, key in (foreign_codes or {}).items()}

    paragraphs = [part for part in re.split(r"\n{2,}", (text or "").strip()) if part.strip()]
    if not paragraphs:
        return GroundedText("")

    kept_paragraphs: list[str] = []
    dropped: set[str] = set()
    unverified: set[str] = set()
    cross: set[str] = set()
    titles: set[str] = set()
    blocked = 0
    for part in paragraphs:
        kept: list[str] = []
        for sentence in _SENTENCE.findall(part):
            verdict = _judge(sentence, verified, reported, mentionable, v_names, m_names,
                             foreign, current_curriculum)
            if not verdict.drop:
                kept.append(sentence)
                continue
            blocked += 1
            if verdict.reason in ("code", "cross") and verdict.code:
                dropped.add(verdict.code)
            if verdict.reason == "cross":
                cross.add(verdict.detail)
            elif verdict.reason == "unverified" and verdict.code:
                unverified.add(verdict.code)
            elif verdict.reason == "title":
                titles.add(verdict.detail)
        body = "".join(kept).strip()
        if body:
            kept_paragraphs.append(body)

    caveat = ""
    if unverified or cross:
        caveat = ("（涉及未核实课程的学分、开课与先修等信息本轮工具没有覆盖，未在此陈述；"
                  "需要的话我可以按你提到的课程去查。）")
    return GroundedText(
        text="\n\n".join(kept_paragraphs),
        dropped_codes=tuple(sorted(dropped)),
        withheld_blocks=blocked,
        unverified_claims=tuple(sorted(unverified)),
        cross_curriculum=tuple(sorted(cross)),
        hallucinated_titles=tuple(sorted(titles)),
        caveat=caveat,
    )


def assert_course_grounded(text: str, *, allowed_codes: Iterable[str]) -> None:
    """零容忍入口：正文出现集外课程代码就抛 `E-SCHEMA-INVALID`。

    答案合成走 `ground_answer` 的删句策略（保体验）；需要留证或做闸门自检的
    场景（测试、离线回放）用这个函数，让违规直接暴露而不是被静默删掉。
    """
    from ai import errors

    allowed = {_normalize(code) for code in allowed_codes if code}
    bad = course_codes(text) - allowed
    if bad:
        raise errors.AIError(
            errors.SCHEMA_INVALID,
            "回答里的课程代码不在本轮证据中。",
            {"codes": sorted(bad)},
        )
