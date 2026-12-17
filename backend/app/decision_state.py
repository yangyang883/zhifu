"""Session-only credit limits. No changes to official records or confirmed preferences."""
import re

from ai.resolution import credit_interval, normalize_credits


def leaves_scenario(text):
    """用户退出/取消假设，要求回到真实目标。此类表述不是新的假设场景。"""
    return bool(re.search(
        r"(?:先)?(?:不|别|不再|不想|不要|算了|不打算)(?:考虑|管|要|继续|提|谈|假设|模拟|这个假设|该假设)"
        r"|取消(?:这个|该)?假设|退出(?:这个|该)?假设|放弃(?:这个|该)?假设|结束(?:这个|该)?假设"
        r"|回到(?:真实|实际|原来|原本|当前)|按(?:真实|实际|原来|原本|当前|我当前的)目标|不考虑.{0,4}假设",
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
            # A question about the student's real records or graduation status is
            # not a continuation of a hypothetical scenario, even when it starts
            # with a connective such as "那".
            r"|毕业风险|学业风险|毕业条件|毕业资格|学分缺口|未通过|挂科|重修|学位|学籍|已修课程|真实情况|实际影响", text):
        return False
    return bool(re.search(r"^(?:那|接着|继续|再|如果照此|按(?:这个|该|此|这样|上面的)假设|照(?:这个|此))|这(?:些|几门|个方向|个假设)|刚才|上一轮|第.{1,3}门|先学哪|为什么|怎么排",text))


def memory_operation(text):
    if re.search(r"(?:不(?:希望|想|需要|允许|用|必|要|应|准)?|别|禁止|拒绝|勿|无需)[^，,。；;]{0,6}(?:记住|记下|保存|存储|记录|记忆|更新|删除|删掉|忘掉|忘记)", text):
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
