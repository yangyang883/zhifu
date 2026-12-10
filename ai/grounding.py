"""学业助手答案的课程代码接地闸门（组员1）。

为什么需要它
============
`backend/app/academic_agent.py` 的答案由模型自由生成。`references` 与
`recommendations` 已有白名单（越界就重答或报错），但**正文里的课程代码没有闸门**。
真实证据 `artifacts/member1-agent-model/qwen-evidence.json` 的 `direct` 用例里，
模型回答交叉验证与留出法之后自行补了一句：

    如需结合你当前修读的《机器学习导论》（课程代码：CS428）……

`CS428` 不在本轮任何工具结果里，方案中也不存在，`evidence_ids` 为空——这是纯生成。
`REVIEW_PROMPT` 的 LLM 段落核对没有拦住它（核对是软判断，会漏）。

本模块只做一件确定性的事
========================
**正文出现的课程代码，必须是本轮工具返回过、用户说过或历史里出现过的**；
否则删掉它所在的段落（只剩一段时按句删），并返回被扔掉的代码供审计。

刻意不做的事
============
- 不判断"这个课程代码的断言有没有证据"——那是 `REVIEW_PROMPT` 的职责，
  本模块只管"这个代码本身是否真实出现在授权集合里"。
- 不校验学分数字、不校验课名、不校验规则编号。数字与课名的误报率太高
  （用户自己会说"18 学分"，方案里也有中文课名），收益不足以抵消误伤。
- 不改写保留段落。删就是删，留下的文字逐字来自模型，便于事后比对。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

# 对外经济贸易大学课程代码形如 ACA101 / CMP330 / BDT211 / ECON101。
# 左边界只排字母数字下划线，是为了让 `catalog-CMP330` 这类证据编号里的代码也能抽出来；
# 右边界排字母数字，避免命中 ISO9001、GPT4、Python3、HTML5、B2B 这类
# "大写字母+数字"但不是课程代码的写法。
_COURSE_CODE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z]{2,4}-?\d{3})(?![0-9A-Za-z_-])")

# 句末标点或换行作为一个切分点；保留标点本身，拼回去时不需要补。
_SENTENCE = re.compile(r"[^。！？\n]+[。！？\n]?")


def _normalize(code: str) -> str:
    return code.upper().replace("-", "")


def course_codes(text: str | None) -> set[str]:
    """抽取文本里所有课程代码，归一成 `CMP330` 这种无连字符大写形式。"""
    if not text:
        return set()
    return {_normalize(match.group(1)) for match in _COURSE_CODE.finditer(text)}


@dataclass(frozen=True)
class GroundedText:
    """接地结果。`dropped_codes` 非空就说明原文有内容被删。"""

    text: str
    dropped_codes: tuple[str, ...] = ()
    withheld_blocks: int = 0

    @property
    def changed(self) -> bool:
        return bool(self.dropped_codes)


def _strip_sentences(text: str, allowed: set[str]) -> tuple[str, set[str], int]:
    kept: list[str] = []
    dropped: set[str] = set()
    blocked = 0
    for sentence in _SENTENCE.findall(text):
        bad = course_codes(sentence) - allowed
        if bad:
            dropped |= bad
            blocked += 1
        else:
            kept.append(sentence)
    return "".join(kept).strip(), dropped, blocked


def ground_answer(text: str, *, allowed_codes: Iterable[str]) -> GroundedText:
    """把 `text` 里越界的课程代码连同所在段落一起去掉。

    `allowed_codes` 由调用方从本轮工具结果、用户原话、对话历史构造。
    段落多于一段时按段处理（真实答案通常是"正文 + 补充建议"两段，
    补充建议正是模型爱编课程代码的地方）；只有一段时退化到按句处理，
    避免因为一句话把整段正确解释丢掉。
    """
    allowed = {_normalize(code) for code in allowed_codes if code}
    paragraphs = [part for part in re.split(r"\n{2,}", (text or "").strip()) if part.strip()]
    if not paragraphs:
        return GroundedText("", (), 0)

    if len(paragraphs) == 1:
        stripped, dropped, blocked = _strip_sentences(paragraphs[0], allowed)
        return GroundedText(stripped, tuple(sorted(dropped)), blocked)

    kept: list[str] = []
    dropped: set[str] = set()
    blocked = 0
    for part in paragraphs:
        bad = course_codes(part) - allowed
        if bad:
            dropped |= bad
            blocked += 1
            continue
        kept.append(part)
    return GroundedText("\n\n".join(kept), tuple(sorted(dropped)), blocked)


def assert_course_grounded(text: str, *, allowed_codes: Iterable[str]) -> None:
    """零容忍入口：正文出现集外课程代码就抛 `E-SCHEMA-INVALID`。

    答案合成走 `ground_answer` 的**删段落**策略（保体验）；需要留证或做闸门自检的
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
