"""Session-only credit limits. No changes to official records or confirmed preferences."""
import re
from dataclasses import dataclass

from ai.resolution import credit_interval, normalize_credits


def leaves_scenario(text):
    """用户退出/取消假设，要求回到真实目标。此类表述不是新的假设场景。

    先要求出现明确的假设/退出语境：否定词与「要」等普通动词相邻时
    （「之前那个方向不要了」）只是放弃某个对象，不是退出假设场景。
    """
    if not re.search(r"假设|模拟|取消|退出|放弃|结束|回到|恢复|继续之前|原目标"
                     r"|按(?:真实|实际|原来|原本|当前|照)|原本的目标", text or ""):
        return False
    return bool(re.search(
        r"(?:先)?(?:不|别|不再|不想|不要|算了|不打算)(?:考虑|管|继续|提|谈|假设|模拟|这个假设|该假设)"
        r"|取消.{0,6}假设|退出.{0,6}假设|放弃.{0,6}假设|结束.{0,6}假设"
        r"|回到.{0,6}(?:真实|实际|原来|原本|当前|原目标|原来的|原本的|之前的|正式)"
        r"|按(?:真实|实际|原来|原本|当前|我当前的)目标"
        r"|按(?:照|着)?我?原(?:本|来)?的?(?:目标|方向|推荐|清单|规划)"
        r"|继续之前的推荐|恢复.{0,6}(?:推荐|清单|目标|方向)|不考虑.{0,4}假设",
        text))


def exploration(text):
    # "主要要是" contains "要是" across a word boundary; only treat it as a
    # conditional marker when it actually opens a clause. Leaving a scenario
    # is a return to reality, not a new hypothesis.
    if leaves_scenario(text):
        return False
    return bool(re.search(r"假设|模拟|假如|倘若|如果|假使|(?<![主重只不])要是|(?<![a-z])what\s+if", text, re.I))


def continues_scenario(text):
    if leaves_scenario(text) or re.search(
            r"回到|恢复|原来|原目标|真实|实际|正式|取消|我的目标|改成|记住|保存|删除|不再假设"
            r"|决定|改做|后来|目标更新|更新一下|把.{0,8}目标|改回|重新定"
            # A question about the student's real records or graduation status is
            # not a continuation of a hypothetical scenario, even when it starts
            # with a connective such as "那".
            r"|毕业风险|学业风险|毕业条件|毕业资格|学分缺口|未通过|挂科|重修|学位|学籍|已修课程|真实情况|实际影响", text):
        return False
    return bool(re.search(r"^(?:那|接着|继续|再|如果照此|按(?:这个|该|此|这样|上面的)假设|照(?:这个|此))|这(?:些|几门|个方向|个假设)|刚才|上一轮|第.{1,3}门|先学哪|为什么|怎么排",text))


def memory_operation(text):
    # 「的」排除名词化搭配（「这一类别的自动记忆」里的「别」不是否定词）。
    if re.search(r"(?:不(?:希望|想|需要|允许|用|必|要|应|准)?|别|禁止|拒绝|勿|无需)[^，,。；;的]{0,6}(?:记住|记下|保存|存储|记录|记忆|更新|删除|删掉|忘掉|忘记)", text):
        return "refuse"
    if exploration(text) or re.search("仅本次|临时|暂时|只限这次", text):
        return "temporary"
    if re.search(r"(?:偏好|记忆|习惯).{0,6}(?:不变|照旧|原样|没变)", text):
        return "unchanged"
    if re.search(r"还记得|记住了.{0,8}(?:什么|哪些|吗|没)|(?:之前|曾经|上次).{0,10}(?:记住|保存|记录)|(?:查看|读取|查询|回忆).{0,10}(?:偏好|记忆)|(?:记住|保存)的.{0,8}(?:吗|什么|哪些)", text):
        return "read"
    if re.search(r"删除|忘掉|清除|移除|忘记|删掉", text):
        return "delete"
    if re.search(r"更新|修改|改为|改成", text) and re.search("偏好|记忆|习惯|目标",text):
        return "update"
    return "set"


# 明确要求把本人学业自述纳入「自动学业记忆」的措辞，与正式长期学分偏好的
# 授权式保存是两类不同操作：前者由 opt-in 设置下的结构化提取承载，后者必须
# 继续走 MemoryGuard 候选/确认流程。两套词表都不针对具体问句或职业方向。
_SAVE_WORDS = re.compile(r"记住|记一下|记下|记好|存为|存下|存成|设成|定成|登记成|保存(?:下来)?|保存为|记录下来")
_SAVE_PREFERENCE_HINT = re.compile(
    r"(?:正式|长期).{0,4}偏好|偏好.{0,6}(?:保存|记住|记下)|学分.{0,6}(?:软目标|偏好|长期目标)"
    r"|(?:每学期|每个?学期|平常|平时).{0,12}\d{1,2}(?:\.\d+)?\s*学分")
_SAVE_READBACK = re.compile(r"记不住|记不得|没记住|记不清|不用记|不要记|别记|无需记|不要保存|别保存|不用保存|不需要保存|无需保存")


def _save_clauses(text):
    """保存动作与保存对象必须在同一分句，避免复合消息里跨句误判。"""
    return [part.strip() for part in re.split(r"[。！？!；;，,、\n]", text or "") if part.strip()]


def personal_memory_save(text):
    """明确要求记住本人稳定学业自述（目标/兴趣/能力/习惯/时间），非正式学分偏好。"""
    if not text or memory_operation(text) not in {"set", "update"} or exploration(text):
        return False
    if formal_preference_save(text):
        return False
    if _SAVE_READBACK.search(text) or _SAVE_REFERENCE.search(text):
        return False
    clauses = _save_clauses(text)
    if not any(_SAVE_WORDS.search(c) for c in clauses):
        return False
    # 只有「同一分句内既要求保存又点明正式长期学分偏好」才属于授权式保存。
    for clause in clauses:
        if _SAVE_WORDS.search(clause) and (_SAVE_PREFERENCE_HINT.search(clause)
                                           or re.search(r"\d{1,2}(?:\.\d+)?\s*学分", clause)):
            return False
    return True


def formal_preference_save(text):
    """明确要求保存正式长期学分偏好，必须保留授权与确认流程。"""
    if not text or memory_operation(text) not in {"set", "update"} or exploration(text):
        return False
    if _SAVE_READBACK.search(text) or _SAVE_REFERENCE.search(text):
        return False
    clauses = _save_clauses(text)
    if any(_SAVE_WORDS.search(c) and _SAVE_PREFERENCE_HINT.search(c) for c in clauses):
        return True
    # 句末追加的保存请求（「…长期偏好/每学期学分软目标…，请保存下来」）仍属于
    # 正式偏好保存；复合消息里的其他业务要求不会被吞掉。
    return (bool(clauses) and bool(_SAVE_WORDS.search(clauses[-1]))
            and any(_SAVE_PREFERENCE_HINT.search(c) for c in clauses[:-1])
            and not re.search(r"推荐|规划|查询|选课|分析|审核|生成|方案|求解|比较|再算", text))


# ---------------------------------------------------------------- 记忆业务操作契约
# 明确的记忆/偏好/目标操作是一个独立任务类别：它既不是普通咨询，也不是
# 推荐清单的复用/替换，更不是只读的 confirmed_preferences 查询。这里只判定
# 「要求执行什么操作、操作什么对象、是否走正式授权、对象是否明确」，不解析
# 具体取值，也不针对任何问句、方向或词表外的语义推理。
_MEMORY_OBJECT = re.compile(r"偏好|记忆|习惯|目标|自述|画像|档案|约束|风格|方式|设置")
_MEMORY_PREFERENCE = re.compile(r"偏好|长期.{0,4}(?:设置|条件)")
_MEMORY_GOAL = re.compile(r"目标|升学|职业发展|职业方向")
_MEMORY_CATEGORY = re.compile(r"类别|分类|这一类|这类")
_MEMORY_HINT = re.compile(r"记忆|自述|画像|习惯|档案")
_MEMORY_UPDATE_VERB = re.compile(r"更新|修改|改为|改成|换成|换掉|改为|调整(?:为|成|一下)?|改一下|改下|重新定|定成")
_MEMORY_REVOKE = re.compile(r"撤销|取消|解除|不再限制|去掉|别再按")
_MEMORY_TEMPORARY_OBJECT = re.compile(r"临时|暂时|仅本次|本次|这学期|本学期|限制|约束|条件")
_MEMORY_CLEAR = re.compile(r"清空|清掉|全部删|所有.{0,6}(?:偏好|记忆)|这类.{0,4}(?:都|全)")
_MEMORY_POINTED = re.compile(r"这条|那条|就是那个|已确认|指定|上面|刚才|『|「|《|该条|当前|这一类|这类|类别|关于.{0,10}(?:记忆|自述|偏好|习惯)|[A-Za-z0-9:_-]{8,180}")
# 明确点名正式记忆（含记忆标识、已确认偏好）的删除/替换走既有授权链路；
# 自动学业记忆里的自述、习惯与类别清空由 opt-in 设置下的结构化提取承载。
_FORMAL_MEMORY_OBJECT = re.compile(
    r"(?:删除|删掉|忘掉|清空|清掉|清除|移除|撤销).{0,16}(?:偏好|长期记忆|正式记忆|已确认|确认过|[A-Za-z0-9:_-]{8,})")
_AUTOMATIC_MEMORY_OBJECT = re.compile(r"自动学业记忆|自述|习惯|画像|这一类|这类|类别")


@dataclass(frozen=True)
class MemoryRequest:
    operation: str = "none"     # add/read/update/replace/unchanged/revoke_temporary/delete/clear/explore/refuse/none
    subject: str = "unknown"    # preference/goal/hint/category/constraint/unknown
    formal: bool = False        # 需要 MemoryGuard 提案与授权，不是自动学业记忆
    ambiguous: bool = False     # 目标对象不明确，只能最小澄清


def memory_contract(text):
    """把本轮自然语言请求收敛成一条记忆操作契约（纯函数、无状态、无模型调用）。"""
    text = text or ""
    op = memory_operation(text)
    # 退出假设/撤销临时条件优先于「假设」「临时」等词本身：它们是回到真实状态，
    # 不是新的假设场景，也不得写入正式长期目标。
    if leaves_scenario(text) or (_MEMORY_REVOKE.search(text) and _MEMORY_TEMPORARY_OBJECT.search(text)):
        return MemoryRequest("revoke_temporary", "constraint")
    if exploration(text) or op == "temporary":
        return MemoryRequest("explore")
    if op == "refuse":
        return MemoryRequest("refuse")
    subject = ("preference" if _MEMORY_PREFERENCE.search(text) else
               "goal" if _MEMORY_GOAL.search(text) else
               "category" if _MEMORY_CATEGORY.search(text) else
               "hint" if _MEMORY_HINT.search(text) else "unknown")
    # 只有当轮次点名了具体对象（指示词、引述原话）或明确给出目标/类别，
    # 才算完成对象定位；否则不做猜测，交给最小澄清。
    pointed = bool(_MEMORY_POINTED.search(text)) or subject in {"goal", "category"}
    formal = (subject == "preference" or
              (bool(_FORMAL_MEMORY_OBJECT.search(text)) and not _AUTOMATIC_MEMORY_OBJECT.search(text)))
    if op == "unchanged":
        return MemoryRequest("unchanged", subject)
    if op == "read":
        return MemoryRequest("read", subject)
    if op == "delete" or (_MEMORY_CLEAR.search(text) and _MEMORY_OBJECT.search(text)):
        return MemoryRequest("clear" if _MEMORY_CLEAR.search(text) else "delete",
                             subject, formal=formal, ambiguous=not pointed)
    if op == "update" or (_MEMORY_UPDATE_VERB.search(text) and _MEMORY_OBJECT.search(text)):
        # 正式长期偏好的替换仍走既有提案/授权机制，不能按普通自述修改静默写入。
        return MemoryRequest("replace" if formal else "update", subject,
                             formal=formal, ambiguous=not pointed)
    if formal_save_request(text):
        return MemoryRequest("add", "preference", formal=True)
    if personal_memory_save(text):
        return MemoryRequest("add", "hint")
    return MemoryRequest("none", subject)


_EXPLICIT_SAVE_ACTION = re.compile(
    r"记住|记一下|记下|记好|存为|存下|存成|设成|定成|登记成|保存为|保存下来|保存成|保存一下|帮我保存|请保存|正式保存")
# 引用/沿用已保存的偏好（「按我保存的长期偏好」「记住的偏好」）是读取，不是新增保存动作。
_SAVE_REFERENCE = re.compile(
    r"(?:按|照|沿用|根据|用|读取|查询|查看|核对|回顾|依照).{0,10}(?:保存|存下|记住|记下|偏好|记忆)"
    r"|(?:已|之前|上次|原来).{0,4}(?:保存|存下|记住|记下)"
    r"|(?:保存|存下|记住|记下)的.{0,10}(?:偏好|记忆|目标|习惯|条件)")


def formal_save_request(text):
    """明确要求把一条长期偏好正式保存（B 类，必须走授权提案），而非引用既有偏好。"""
    if not text or memory_operation(text) not in {"set", "update"} or exploration(text):
        return False
    if _SAVE_READBACK.search(text) or _SAVE_REFERENCE.search(text):
        return False
    if not _EXPLICIT_SAVE_ACTION.search(text):
        return False
    from ai.intent_schema import Scope
    from ai.resolution import scope_from_text
    return formal_preference_save(text) and scope_from_text(text) is Scope.LONG_TERM


def temporary_scope(text):
    """仅本轮/本学期的条件，不是可长期保留的稳定自述。"""
    if not text or exploration(text):
        return False
    return bool(re.search(
        r"仅本次|仅此一次|只此一次|只限这次|临时|暂时|这次|本次|这学期|本学期|下学期|先按这个条件",
        text))


# 本轮「要求执行的操作」的通用语义词表。用于把明确的重新求解动作与
# 只是顺带陈述的学分边界、程度/负担描述、真正的对象比较区分开，
# 不针对任何具体问句或职业方向。
_RESOLVE_ACTION = re.compile(
    r"重(?:新)?(?:算|排|求解|规划|生成|安排|出|做)|再(?:算|排|求解|规划|做|来一?[版份次])"
    r"|改.{0,4}(?:后|完|成).{0,6}(?:算|排|规划|求)|按.{0,10}(?:条件|上限|约束|边界).{0,6}(?:算|排|规划|求)")
_DEGREE_MODIFIER = re.compile(
    r"比较(?:碎|忙|紧|松|轻|重|难|易|多|少|高|低|大|小|快|慢|强|弱|差|好|累|闲)"
    r"|(?:碎|忙|紧|松|轻|重|难|多|少|高|低|大|小|累|闲)(?:一点|一些|不少|得多)"
    r"|负担(?:比较|更|有点|挺)?(?:轻|重|大|小)")
_BOUND_RESET = re.compile(r"改成|改为|调整为|调成|定在|设为|上限|下限|封顶")
_CONSULTATION_REQUEST = re.compile(
    r"(?:整理|总结|回顾|梳理|归纳).{0,12}(?:个人|我的|情况|经历|说过|告诉|背景|自述)"
    r"|(?:个人|我的|告诉过你的).{0,12}(?:情况|经历|背景).{0,6}(?:整理|总结|回顾|梳理)"
    r"|(?:没想清楚|不确定|纠结|迷茫|还没决定|不知道).{0,24}(?:方向|路线|偏|还是|适合)"
    r"|(?:(?:两条|几条|两个|几个|不同).{0,8}(?:路线|方向|路径|侧重|发展))"
    r"|(?:兴趣|擅长|适合).{0,12}(?:分析|探索|看看|建议|聊聊)"
    r"|(?:帮我|给我).{0,8}(?:看看|分析|梳理|讲讲|说说).{0,12}(?:路线|方向|侧重|差异|区别|情况)"
    r"|(?:一般|通用).{0,6}(?:学习方法|学习建议|能力要求)")


def reoperation(text):
    """对已有方案/清单/规划明确要求重新求解，而不是只陈述一个约束。"""
    return bool(_RESOLVE_ACTION.search(text or ""))


def degree_expression(text):
    """程度或负担描述（「时间比较碎」里的「比较」不是对象比较动作）。

    关联/相关性/优先级是对课程对象的分析操作词，不属于程度修饰，
    不能被当成「比较」的副词用法而屏蔽掉真正的对象操作。
    """
    if re.search(r"关联|相关性|关联度|优先级|降级|降权", text or ""):
        return False
    return bool(_DEGREE_MODIFIER.search(text or ""))


def bound_reset(text):
    """本轮明确重设学分边界的动作；可作为求解的硬约束进入 Planner。"""
    return bool(_BOUND_RESET.search(text or "") and re.search(r"学分", text or ""))


def official_fact_request(text):
    """是否要求核验本校课程/规则/政策类公开事实。"""
    return bool(re.search(
        r"(?:课程|培养方案|规则|政策|学分|先修|必修|选修|目录|开课|毕业|课表)"
        r".{0,12}(?:多少|几学分|是什么|有哪些|哪些|有没有|是否|规定|要求|查一下|查出|列出|属于)"
        r"|[A-Za-z]{2,5}\d{3,4}|《[^》]+》|(?:查|核对|核实).{0,8}(?:课程|规则|政策|学分)", text or ""))


def consultation_intent(text):
    """个人经历总结、兴趣分析、方向探索与一般学习建议属于咨询，不是目录查询。"""
    return bool(_CONSULTATION_REQUEST.search(text or ""))


def new_object_request(text):
    """明确要求新建业务对象（新推荐/新清单），不复用已有对象。"""
    return bool(re.search(
        r"(?:重新|另外|再|新)(?:推荐|挑|选|排|生成|做|定)"
        r"|从.{0,10}(?:专业|目录|培养方案|课程).{0,10}(?:挑|选|推荐|排)", text or ""))


def session_limits(text, previous):
    bounds = dict(previous)
    if exploration(text) or re.search(r"别人|同学|例如|假定|打个比方", text):
        return bounds
    active = True
    for clause in re.split(r"[，,。；;]|(?=下个?学期|这学期|本学期|上学期|未来学期|这次|本次|每个?学期|大[一二三四])", normalize_credits(text).replace("下下学期","未来学期")):
        if re.match(r"下个?学期|这次|本次", clause):
            active = True
        elif re.match(r"这学期|本学期|未来学期|大[一二三四]|上学期|每个?学期", clause):
            active = False
        # 一个明确的边界重设动作是本轮要执行的操作，不能因为同一句里
        # 出现「这学期」等背景状语就被整段判为非本轮约束。
        if bound_reset(clause):
            active = True
        if not active or re.search(r"平常|平时|通常|长期|吗|么|能不能|可不可以|多少|是不是|怎么样|行不行|合适不|不想修|并非|不是|不要取消", clause):
            continue
        if re.search(r"每学期|每个学期|[?？]|能否|要不要|是否", clause):
            continue
        if re.search(r"撤销|取消|解除|去掉|不再限制|删除", clause):
            if not re.search(r"不要|别|不能|不想", clause) and re.search("学分|上限|下限", clause):
                for name, opposite in (("max_credits","下限"), ("min_credits","上限")):
                    if opposite not in clause:
                        bounds.pop(name, None)
            continue
        if re.search(r"之前|原来|曾经", clause):
            continue
        interval = credit_interval(clause)
        if interval:
            low, high, hard = interval
            if hard and 0 <= low <= high <= 40:
                bounds.update(min_credits=low, max_credits=high)
            continue
        if re.search("尽量|最好|争取|左右|大约", clause):
            continue
        fixed = re.search(r"(?:必须(?:修读|选修|选|修)?|固定(?:为|在|修)?|恰好修|正好修|只修|严格修)\s*(\d+(?:\.\d+)?)\s*学分(?!以内|以上)", clause)
        if fixed and float(fixed[1]) <= 40:
            bounds.update(min_credits=float(fixed[1]), max_credits=float(fixed[1]))
            continue
        number = r"(\d{1,2}(?:\.\d+)?)\s*学分"
        for key, prefix, suffix in (
            ("max_credits", r"最多|至多|只能|别超过|不高于|不得高于|不(?:能|得|要|可)?超过|上限|封顶|不能高于", "以内|封顶|为上限"),
            ("min_credits", r"至少|最少|不(?:能|得)?低于|下限", "以上|为下限"),
        ):
            match = re.search(rf"(?:{prefix})(?:只能|选修|修读|可以|能|可|选|修|是|为|改成|改为|定在|到|\s)*{number}", clause)
            # Generic bound-reset verbs ("上限收紧到/放宽到/调整到 X 学分") are a
            # real hard-constraint change, not a soft preference. Keep the gap
            # bounded and numeric-free so no unrelated number can be captured.
            match = match or re.search(rf"(?:{prefix})[^\d]{{0,8}}{number}", clause)
            match = match or re.search(rf"(?<![\d.]){number}(?:{suffix})", clause)
            if match and float(match[1]) <= 40:
                bounds[key] = float(match[1])
    return bounds


def limit_statement(text, limits):
    """Only consume a standalone numeric field, never swallow a mixed request."""
    return bool(limits and re.fullmatch(
        r"\s*(?:(?:我|下学期|下个学期|这次|本次|总共|总计|一共|总学分|学分)\s*){0,4}"
        r"(?:最多|至多|只能|别超过|不高于|不得高于|不(?:能|得|要|可)?超过|上限|至少|最少|下限)"
        r"(?:只能|选修|修读|可以|能|可|选|修|是|为|改成|改为|定在|到|\s)*"
        r"\d{1,2}(?:\.\d+)?\s*学分[。！.\s]*", normalize_credits(text)))


def explain_limits(limits, target):
    parts = []
    if target:
        parts.append(f"每学期 {target:g} 学分是长期软目标，可以根据实际情况调整。")
    if "min_credits" in limits:
        parts.append(f"下学期至少修 {limits['min_credits']:g} 学分。")
    if "max_credits" in limits:
        parts.append(f"下学期最多修 {limits['max_credits']:g} 学分，这是硬上限，不需要凑满。")
    return "".join(parts)
