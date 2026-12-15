"""Session-only credit limits. No changes to official records or confirmed preferences."""
import re

from ai.resolution import credit_interval


def exploration(text):
    return bool(re.search(r"假设|模拟|假如|倘若|如果(?:我|改|换|将|把|去)|what.if", text, re.I))


def session_limits(text, previous):
    bounds = dict(previous)
    if exploration(text) or re.search(r"本学期|这学期|别人|同学|例如", text):
        return bounds
    for clause in re.split(r"[，,。；;]", text):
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
        number = r"(\d{1,2}(?:\.\d+)?)\s*学分"
        for key, prefix, suffix in (
            ("max_credits", r"最多|至多|只能|不(?:能|得|要|可)?超过|上限|封顶|不能高于", "以内|封顶|为上限"),
            ("min_credits", r"至少|最少|不(?:能|得)?低于|下限", "以上|为下限"),
        ):
            match = re.search(rf"(?:{prefix})(?:只能|选修|修读|选|修|是|为|改成|改为|定在|到|\s)*{number}", clause)
            match = match or re.search(rf"(?<![\d.]){number}(?:{suffix})", clause)
            if match and float(match[1]) <= 40:
                bounds[key] = float(match[1])
    return bounds


def limit_statement(text, limits):
    """Only consume a standalone numeric field, never swallow a mixed request."""
    return bool(limits and re.fullmatch(
        r"\s*(?:(?:我|下学期|下个学期|总共|总计|一共|总学分|学分)\s*){0,4}"
        r"(?:最多|至多|只能|不(?:能|得|要|可)?超过|上限|至少|最少|下限)"
        r"(?:只能|选修|修读|选|修|是|为|改成|改为|定在|到|\s)*"
        r"\d{1,2}(?:\.\d+)?\s*学分[。！.\s]*", text))


def explain_limits(limits, target):
    parts = []
    if target:
        parts.append(f"每学期 {target:g} 学分是长期软目标，可以根据实际情况调整。")
    if "min_credits" in limits:
        parts.append(f"下学期至少修 {limits['min_credits']:g} 学分。")
    if "max_credits" in limits:
        parts.append(f"下学期最多修 {limits['max_credits']:g} 学分，这是硬上限，不需要凑满。")
    return "".join(parts)
