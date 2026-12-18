"""个人目标、兴趣、基础能力与学习困难的语义理解（组员1 · D10）。

定位
====
本模块**只做词表映射与作用域判定**，不调用模型、不做推理、不写数据库。它回答三件事：

1. 这句话表达了哪一类长期目标（保研 / 考研 / 出国 / 科研读博 / 就业 / 公考 / 转专业）；
2. 用户自述了哪些兴趣方向、基础强项与短板、负担与畏难点；
3. 这些信号在本轮算什么证据等级 —— 一律 `USER_DECLARED`，**不能**升级成官方事实。

为什么由词表而不是模型来做
==========================
推荐理由、路径阶段和风险解释最终会写进用户看到的正文。如果"用户目标"由模型每轮
自由概括，同一句话在两轮里可能变成两个目标，跨轮调整就失去可比性（D08 的目标变化
回归正是踩在这上面）。词表映射的代价是召回有限，收益是**同一句话永远得到同一个结论**，
且可以在测试里钉住"目标从 A 变成 B"的判定。

三条边界
========
1. 只服务**本轮上下文与建议措辞**：写长期记忆仍走 `MemoryProposal` + 用户确认，
   本模块不产出任何提案；
2. 认不出就不猜：返回 `None` / 空元组，让模型按一般建议处理或走澄清；
3. 目标变化以**用户自己说过的话**为准（本轮 vs 历史），不看模型自述；
   两侧任一有歧义（一句话里出现两个目标）就不宣布"变了"，避免误伤。
"""

from __future__ import annotations

from dataclasses import dataclass
import re

# ---------------------------------------------------------------- 词表

#: 目标类别：(键, 中文标签, 识别用语)。顺序即优先级，用于一句话命中多个时的取舍。
GOALS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("baoyan", "保研", ("保研", "推免", "免试攻读", "本校读研")),
    ("overseas", "出国留学", ("出国", "留学", "海外硕士", "申研", "申请海外", "交换项目")),
    ("phd", "科研/读博", ("读博", "读博士", "博士", "走学术", "做科研", "发论文", "科研道路")),
    ("grad_exam", "考研", ("考研", "考研究生", "研究生考试", "统考")),
    ("civil", "公考/事业单位", ("考公", "公务员", "选调生", "事业单位")),
    ("transfer", "转专业", ("转专业", "换专业", "转到别的专业")),
    ("employment", "就业", ("找工作", "求职", "就业", "秋招", "春招", "进企业", "去企业",
                            "进公司", "去互联网", "入职", "上班")),
)

#: 兴趣方向：(键, 标签, 识别用语, 可作检索词的词)。用语刻意选具体词，
#: 避免「程序设计」命中「设计」、「数据管理」命中「管理」这类误判。
INTERESTS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("database", "数据库", ("数据库", "SQL", "数据仓库", "数据建模"), ("数据库", "SQL")),
    ("ai", "人工智能", ("人工智能", "机器学习", "深度学习", "大模型", "神经网络"),
     ("人工智能", "机器学习")),
    ("algorithm", "算法", ("算法", "数据结构", "复杂度", "算法竞赛"), ("算法", "数据结构")),
    ("data", "数据分析", ("数据分析", "数据科学", "数据挖掘"), ("数据分析", "统计")),
    ("security", "网络安全", ("网络安全", "信息安全", "密码学", "渗透测试"), ("信息安全", "网络安全")),
    ("network", "计算机网络", ("计算机网络", "网络协议", "通信网络"), ("计算机网络", "网络")),
    ("software", "软件开发", ("软件工程", "前端开发", "后端开发", "全栈", "程序设计"),
     ("软件工程", "程序设计")),
    ("finance", "金融", ("金融", "投资", "证券", "银行", "量化", "财务"), ("金融", "投资")),
    ("economics", "经济学", ("经济学", "宏观", "微观经济"), ("经济学",)),
    ("law", "法学", ("法学", "法律", "合规", "民商法"), ("法学", "法律")),
    ("language", "语言", ("语言学", "翻译", "英语专业", "日语", "跨文化"), ("语言", "翻译")),
    ("marketing", "市场营销", ("市场营销", "营销", "品牌", "广告"), ("市场营销", "营销")),
    ("management", "管理", ("管理学", "人力资源", "组织管理", "运营管理"), ("管理学", "管理")),
    ("design", "设计", ("交互设计", "视觉设计", "产品设计", "平面设计", "用户体验"),
     ("设计", "用户体验")),
    ("hardware", "硬件/电子", ("嵌入式", "硬件", "电子工程", "芯片", "电路", "通信工程"),
     ("嵌入式", "电子")),
)

#: 基础能力：弱项 / 强项用语，均自带方向词，命中即可判定方向。
WEAK_FOUNDATION: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("数学", ("数学不好", "数学差", "数学薄弱", "数学基础差", "高数挂了", "高数没学好",
              "不会数学", "数学吃力", "数学头疼", "数学不太行", "数学不太好", "数学不行",
              "数学比较弱", "数学很弱", "数学一般", "数学平平")),
    ("编程", ("编程零基础", "不会编程", "编程不行", "编程薄弱", "代码写得少", "代码能力弱",
              "编程吃力", "没写过代码")),
    ("英语", ("英语不好", "英语差", "英语薄弱", "英语吃力", "英语基础差", "四级没过")),
    ("写作", ("写作不好", "写作差", "不会写论文", "论文写不好", "表达不好")),
    ("统计与数据分析", ("统计分析比较弱", "统计分析较弱", "统计分析薄弱", "统计基础差",
                    "统计不好", "统计吃力", "数据分析比较弱", "数据分析薄弱", "数据分析吃力")),
)

STRONG_FOUNDATION: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("数学", ("数学好", "数学不错", "数学强", "擅长数学", "数学拿高分")),
    ("编程", ("编程能力强", "编程不错", "会Python", "会Java", "写代码没问题", "代码写得熟")),
    ("英语", ("英语好", "英语不错", "雅思", "托福", "英语流利")),
    ("写作", ("写作好", "擅长写作", "论文写得不错")),
)

#: 强项的口语变体（"编程能力还不错""英语也还行"）。死记整句会漏，所以补一组正则。
STRONG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("数学", re.compile(r"数学(还|也|比较|挺)?(好|不错|可以|挺好|比较好|很强|还行)")),
    ("编程", re.compile(r"(编程|代码|写代码)(能力)?(还|也|比较|挺)?(好|不错|可以|挺好|比较强|很强|还行)")),
    ("英语", re.compile(r"英语(还|也|比较|挺)?(好|不错|可以|挺好|比较好|还行|流利)")),
    ("写作", re.compile(r"写作(还|也|比较|挺)?(好|不错|可以|挺好|比较好|还行)")),
    ("数据库", re.compile(r"(SQL|数据库)\s*(还|也|比较|挺)?(行|不错|可以|挺好|比较好)")),
)

#: 时间/精力负担。这类信号会直接影响"每学期修几门"的建议语气。
#: 口语里"时间"和程度词之间常插"也/比较/有点"，所以用正则而不是死记整句。
LOADS: tuple[str, ...] = (
    "时间不多", "时间少", "没时间", "时间紧", "时间有限", "兼职", "打工", "实习忙",
    "课太多", "精力有限", "工作忙", "带娃", "身体原因", "通勤时间长",
)
LOAD_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"时间(也|比较|很|有点|实在)?(不多|不够|紧|少)"),
    re.compile(r"精力(也|比较|很|有点)?(有限|不够|跟不上)"),
    re.compile(r"只有(晚上|周末|夜里|假期)"),
)

#: 学习困难/畏难表达。与"某门课难不难"这种课程属性询问区分：这里只认自述状态。
DIFFICULTIES: tuple[str, ...] = (
    "学不动", "跟不上", "听不懂", "吃力", "畏难", "挂过", "挂科", "压力大", "焦虑",
    "害怕", "没信心", "基础差", "学得慢",
)
DIFFICULTY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"压力(有点|比较|很|挺)?大"),
    re.compile(r"跟不(上|动)"),
    re.compile(r"听不(懂|明白)"),
    re.compile(r"挂(过|科)"),
    re.compile(r"(有点|比较|很)?(吃力|畏难|焦虑)"),
)

#: 本轮 vs 历史里"目标"文本的截断长度，避免把整段话塞进 brief。
_MAX_LABELS = 4


def _ascii_boundary(term: str) -> re.Pattern[str]:
    """纯 ASCII 词（SQL、AI）加边界，避免命中 MAIL 之类。"""
    if term.isascii():
        return re.compile(r"(?<![A-Za-z])" + re.escape(term) + r"(?![A-Za-z])", re.IGNORECASE)
    return re.compile(re.escape(term))


_PATTERNS: dict[str, re.Pattern[str]] = {}


def _hits(text: str, terms: tuple[str, ...]) -> list[str]:
    """命中判定。纯 ASCII 词用边界匹配，中文词用子串（中文没有词边界）。"""
    matched = []
    for term in terms:
        if term.isascii():
            pattern = _PATTERNS.get(term)
            if pattern is None:
                pattern = _PATTERNS[term] = _ascii_boundary(term)
            if pattern.search(text):
                matched.append(term)
        elif term in text:
            matched.append(term)
    return matched


# ---------------------------------------------------------------- 结果结构


@dataclass(frozen=True)
class ProfileSignals:
    """一轮对话里读到的个人信号。全部为 `USER_DECLARED`，不可当官方事实使用。"""

    goal: str | None = None
    goal_label: str | None = None
    previous_goal: str | None = None
    previous_goal_label: str | None = None
    goal_ambiguous: bool = False
    interests: tuple[str, ...] = ()
    strengths: tuple[str, ...] = ()
    gaps: tuple[str, ...] = ()
    loads: tuple[str, ...] = ()
    difficulties: tuple[str, ...] = ()
    evidence: str = "USER_DECLARED"

    @property
    def goal_changed(self) -> bool:
        """目标是否相对历史发生了**明确**变化。任一侧有歧义就不算。"""
        return bool(self.goal and self.previous_goal and self.goal_ambiguous is False
                    and self.goal != self.previous_goal)

    @property
    def previous_label(self) -> str | None:
        """"旧目标"的中文标签；只在确实换过时才有意义。"""
        return self.previous_goal_label if self.goal_changed else None

    def brief(self) -> dict:
        """给模型的紧凑上下文。字段名刻意直白，避免模型把它当官方数据。

        兴趣按**中文标签**给出：模型需要的是能直接写进理由的方向词，
        内部键（`database`）留在本模块里做排序与检索。
        **空字段直接省略**：把 `goal: null, interests: []` 交给模型，它会把
        "用户本轮没说"读成"关键信息缺失"，于是先追问而不是先检索（真实探针踩过）。
        """
        brief: dict = {"evidence": self.evidence}
        if self.goal_label:
            brief["goal"] = self.goal_label
        if self.previous_label:
            brief["goal_changed_from"] = self.previous_label
        for name, values in (("interests", [interest_label(key) or key for key in self.interests]),
                             ("strengths", list(self.strengths)), ("gaps", list(self.gaps)),
                             ("loads", list(self.loads)), ("difficulties", list(self.difficulties))):
            if values:
                brief[name] = values
        brief["note"] = "以上仅为用户自述，不是官方核验事实；为空表示本轮没有自述，不是信息缺失，也不是澄清理由。"
        return brief

    def search_terms(self) -> tuple[str, ...]:
        """兴趣方向可直接当检索词用，顺序保留词表顺序。"""
        terms: list[str] = []
        for key, _label, _triggers, words in INTERESTS:
            if key in self.interests:
                terms.extend(word for word in words if word not in terms)
        return tuple(terms[:_MAX_LABELS])

    def advisory_notes(self) -> tuple[str, ...]:
        """由信号派生、可直接展示的建议句。每条都显式标注是建议而非官方要求。"""
        notes: list[str] = []
        for area in self.gaps[:2]:
            notes.append(f"你提到{area}是弱项：选课或自学时建议先确认前置基础，必要时先补强"
                         f"（一般学习建议，不是官方要求）。")
        if self.difficulties:
            notes.append("你提到过学习比较吃力：建议每学期门数留出余量，"
                         "具体门数仍需结合开课与学分要求确认（建议）。")
        if self.loads:
            notes.append("你提到时间或精力有限：建议优先时段集中、作业节奏可预期的课程（建议）。")
        return tuple(notes[:3])


def _goal_of(text: str) -> tuple[str | None, str | None, bool]:
    """在一段文本里判定目标。命中多个不同目标时标记歧义，仍返回优先级最高者。"""
    found = [(key, label) for key, label, terms in GOALS if _hits(text, terms)]
    if not found:
        return None, None, False
    key, label = found[0]
    return key, label, len({item[0] for item in found}) > 1


def _pattern_hits(text: str, patterns: tuple[re.Pattern[str], ...]) -> list[str]:
    """正则型信号：命中即把匹配到的原文片段当作标签（可读、可复核）。"""
    found = []
    for pattern in patterns:
        match = pattern.search(text)
        if match:
            found.append(match.group(0))
    return found


def _unique(items: list[str]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for item in items:
        seen.setdefault(item, None)
    return tuple(seen)


def read(text: str, history: str = "") -> ProfileSignals:
    """读本轮原话与历史，产出个人信号。

    `history` 传入**历史用户原话**的拼接文本即可；本函数按"最后出现的目标"当旧目标，
    与人的直觉一致（说过 A，后来说 B，再看回 A 时 A 才是当前目标）。
    """
    text = text or ""
    goal, label, ambiguous = _goal_of(text)
    previous = None
    previous_label = None
    # Stable self-reports (strengths, weak spots, interests, load) survive across
    # turns: they describe the student, not a one-off remark. The goal alone is
    # order-sensitive (the last stated one wins).
    corpus = "\n".join([text, *(line for line in (history or "").splitlines() if line.strip())])
    for line in reversed([line for line in (history or "").splitlines() if line.strip()]):
        key, line_label, line_ambiguous = _goal_of(line)
        if key and not line_ambiguous:
            previous, previous_label = key, line_label
            break

    interests = _unique([key for key, _l, terms, _w in INTERESTS if _hits(corpus, terms)])
    strengths = _unique([area for area, terms in STRONG_FOUNDATION if _hits(corpus, terms)]
                        + [area for area, pattern in STRONG_PATTERNS if pattern.search(corpus)])
    gaps = _unique([area for area, terms in WEAK_FOUNDATION if _hits(corpus, terms)])
    loads = _unique(_hits(corpus, LOADS) + _pattern_hits(corpus, LOAD_PATTERNS))
    difficulties = _unique(_hits(corpus, DIFFICULTIES) + _pattern_hits(corpus, DIFFICULTY_PATTERNS))
    # 自述"基础差"这类笼统表述同时记进 gaps 会让建议重复，这里只保留方向明确的弱项。
    return ProfileSignals(
        goal=goal, goal_label=label, previous_goal=previous, previous_goal_label=previous_label,
        goal_ambiguous=ambiguous, interests=interests, strengths=strengths, gaps=gaps,
        loads=loads, difficulties=difficulties,
    )


def interest_label(key: str) -> str | None:
    return next((label for item, label, _t, _w in INTERESTS if item == key), None)


def goal_label(key: str) -> str | None:
    return next((label for item, label, _t in GOALS if item == key), None)


__all__ = [
    "DIFFICULTIES",
    "GOALS",
    "INTERESTS",
    "LOADS",
    "ProfileSignals",
    "STRONG_FOUNDATION",
    "WEAK_FOUNDATION",
    "goal_label",
    "interest_label",
    "read",
]
