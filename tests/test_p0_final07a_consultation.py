"""FINAL-07A：开放式咨询与任务决策边界的确定性回归。

不请求模型、不写数据库。用假的 task_decision 回执复现「普通咨询被判
deliverable=pathway」的分类链路，并验证咨询/总结/否定/比较/假设与真实
结构化业务（路线、推荐、规划、审核、规则）的边界。
"""
import json
from time import monotonic

import pytest

from backend.app import native_runtime as nr


class _Reply:
    def __init__(self, out):
        self.content = json.dumps(out, ensure_ascii=False)


class _Provider:
    """固定返回模型任务判断；stage 与提示词原样接收，便于核对调用点。"""
    def __init__(self, out):
        self.out = out
        self.calls = []

    def chat_json(self, messages, **kwargs):
        self.calls.append(kwargs.get("stage"))
        return _Reply(self.out)


def decide(message, out=None, history=None, trace=None, **kwargs):
    out = out or {"operation": "pathway"}
    provider = _Provider(out)
    trace = {} if trace is None else trace
    need, _ = nr.evidence_decision(provider, message, history or [], "offline",
                                   monotonic() + 100, trace=trace, **kwargs)
    return need, trace, provider


# ---------- 1. 历史失败离线复现：模型判 pathway，咨询仍是咨询 ----------
@pytest.mark.parametrize("message", [
    "大二过半了，我还没想清楚毕业后往哪边走。先不谈选课，你能不能陪我理一理这个专业常见的几条发展路线？",
    "我更偏想把东西做出来落地，纯粹做研究不太吸引我。",
    "最后把我自己说过的底子和倾向收拢一下，按该先补什么排个序，别替我补没提过的经历。",
])
def test_final06_consultation_no_longer_escalates_to_pathway(message):
    need, trace, _ = decide(message)
    assert need.deliverable == "advice" and need.requires_workspace is False
    assert need.first_tool is None
    assert trace["deliverable"] == "advice"
    assert trace["decisionBasis"] == "咨询/总结/否定类不转成发展路线"
    # 结构化失败模板不再拥有可覆盖的回执边界
    assert nr._DELIVERABLE_RECEIPT.get(need.deliverable) is None


# ---------- 2. 泛化反例：不同方向、背景与表达形式 ----------
@pytest.mark.parametrize("message", [
    "快大三了，我还没定下来以后做偏业务还是偏技术，先随便聊聊几种走法。",
    "我偏爱把原型做出来给人用，坐冷板凳啃理论实在提不起劲。",
    "把我前面讲过的长处和短板归一下，按最该先补的排个序，别擅自添经历。",
    "嵌入式开发和芯片验证这两个方向，平时吃的基本功有什么不一样？",
    "我数学推导一直吃力，但写小工具挺顺，这算哪类岗位更吃得开？",
    "把刚才聊的两条路放一起比一比，各自适合什么性情的人？",
    "接下来半年想自己补补底子，按月给个大致节奏，不用排课表。",
    "上面那段建议我不太认同，先别急着给结论，重新说说理由。",
    "纯粹假想一下，要是我以后转去做医疗信息化，思路会差在哪？",
    "我们这专业未来发展一般分几类？只谈常见情况，不用替我定制。",
    "我平时更喜欢周末集中啃一块内容，这样安排合适吗？",
    "聊聊到毕业之前的长期发展路线大概有哪几种，不用给我生成文件。",
])
def test_consultation_stays_advice_across_phrasings(message):
    need, trace, _ = decide(message)
    assert need.deliverable == "advice" and need.first_tool is None
    assert trace["decisionBasis"] == "咨询/总结/否定类不转成发展路线"


# ---------- 3. 连续上下文：历史里的路线词不得升级当前咨询 ----------
def test_history_does_not_inherit_pathway_into_current_consultation():
    history = [
        {"role": "user", "text": "帮我按培养方案生成一条到毕业的分阶段发展路线。"},
        {"role": "assistant", "text": "已按官方目录给出阶段路线。"},
        {"role": "user", "text": "这条长期发展路线里第二阶段为什么放那几门课？"},
        {"role": "assistant", "text": "按先修关系与目标能力作的分析性说明。"},
        {"role": "user", "text": "我更想把东西落地，纯理论不太吸引我。"},
    ]
    # 模型沿用历史词仍判 pathway；当前句才是任务所有者。
    need, trace, _ = decide("先不谈路线了，把我之前说过的底子和偏好拢一拢。", history=history)
    assert need.deliverable == "advice" and need.first_tool is None
    assert trace["deliverable"] == "advice"
    # 同样历史下，明确要求重做路线仍进入结构化业务
    need2, trace2, _ = decide("按刚才的背景重新生成一条分阶段发展路线。", history=history)
    assert need2.deliverable == "pathway" and need2.requires_workspace is True


# ---------- 4. 泛化正例：真实结构化路线请求 ----------
@pytest.mark.parametrize("message", [
    "帮我按培养方案生成一条到毕业的分阶段发展路线，列出每阶段的课程和实践。",
    "给我规划一下大学剩下几年的学业发展路径，按学期分阶段。",
    "按我的目标制定长期发展路线，分阶段写清楚。",
    "想做跨学期的修读路径规划，直接出一份分阶段的学业路线。",
    "能不能设计一条偏应用能力的发展路径，分阶段列出来？",
])
def test_explicit_pathway_request_keeps_structured_deliverable(message):
    need, trace, _ = decide(message)
    assert need.deliverable == "pathway" and need.requires_workspace is True
    assert nr._DELIVERABLE_RECEIPT.get(need.deliverable) == "academic_pathway"
    assert trace["deliverable"] == "pathway"


def test_grounded_recall_of_saved_route_stays_pathway():
    need, _, _ = decide("回顾一下我已保存路线，说说下一步。",
                        out={"operation": "pathway", "recall_pathway": True})
    assert need.deliverable == "pathway" and need.recall_pathway is True


def test_ungrounded_recall_flag_does_not_escalate_consultation():
    need, _, _ = decide("就随便聊聊我的情况吧。",
                        out={"operation": "pathway", "recall_pathway": True})
    assert need.deliverable == "advice"


# ---------- 5. 真实业务边界：其他工具链不受影响 ----------
@pytest.mark.parametrize("out,message,check", [
    ({"operation": "recommend_courses", "count": 3},
     "我打算往工业软件平台方向走，从本专业里挑几门真正对口的课。",
     lambda n: n.first_tool == "recommend_courses" and n.recommendation == "new"),
    ({"operation": "public_facts"},
     "我们这届通识、通修、专业三类分别要修够多少学分，毕业最低总学分是多少？",
     lambda n: n.deliverable == "catalog"),
    ({"operation": "plan_semester"},
     "这学期想尽量凑到 18 学分，按正式培养方案给我排一组真能落地的课程组合。",
     lambda n: n.deliverable == "semester" and n.first_tool == "plan_semester"),
    ({"operation": "personal_credit_audit"},
     "照我档案里已有的记录核一遍，已通过的学分一共多少？",
     lambda n: n.deliverable == "audit" and n.first_tool == "credit_audit"),
])
def test_real_business_boundary_unchanged(out, message, check):
    need, _, _ = decide(message, out=out)
    assert need is not None and check(need)


# ---------- 6. 分类优先级：咨询语义优先于结构化词 ----------
def test_consultation_semantics_outweigh_pathway_object_words():
    assert nr.consultation_intent("给我列几条常见发展路线的侧重，先聊聊。")
    assert nr.structured_pathway_request("给我列几条常见发展路线的侧重，先聊聊。") is False
    assert nr.structured_pathway_request("我们这专业未来发展一般分几类？只谈常见情况。") is False
    assert nr.structured_pathway_request("别给我生成发展路线，先聊聊方向就行。") is False
    assert nr.structured_pathway_request("纯粹假想一下，要是我改做别的方向，发展路线会怎么变？") is False
    assert nr.structured_pathway_request("给我一份四个月的分阶段准备清单，按月列。") is False
    assert nr.structured_pathway_request("生成一条到毕业的分阶段发展路线。") is True


def test_decision_still_uses_task_decision_stage():
    _, _, provider = decide("把我前面说过的长处归一下。")
    assert provider.calls and provider.calls[0] == "task_decision"
