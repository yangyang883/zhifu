"""Parse explicit Chinese credit limits into the existing current-plan state."""
import re

from ai.resolution import credit_interval, normalize_credits

from .contracts.v3 import IntentClarification, IntentResult, StateDelta

TARGET = "constraints.credit_bounds"
NUMBER = r"(\d{1,2}(?:\.\d{1,2})?)"
SINGLE = rf"(最少|至少|最低|最多|至多|不超过|最高)\s*{NUMBER}\s*学分"
PAIR = rf"{SINGLE}\s*[、，,]\s*{SINGLE}"
FIXED = rf"(?:下学期|改成|改为)?必须修\s*{NUMBER}(?:\s*(?:到|至|[-–])\s*{NUMBER})?\s*个?学分"
REMOVE = r"(?:撤销|取消)(?:刚才的)?(?:学分)?(上限|下限|限制)"


def credit_limit_intent(message, context, source, *, model=None, prompt_version="credit-limits-v1", credit_range=None):
    message = normalize_credits(message)
    text = re.sub(r"[，,]其他条件保持不变$", "", message.strip().rstrip("。！"))
    if match := re.fullmatch(r"(?:如果|假设)下学期少修" + NUMBER + r"学分", text):
        target = next((item.params["value"] for item in context.effective_state
                       if item.key == "goal.target_credits"), None)
        fields = dict(source=source, request_id=context.request_id, prompt_version=prompt_version, model=model)
        if target is not None and float(match[1]) <= target:
            return IntentResult(**fields, intent_type="SCENARIO_SIMULATION", read_only=True,
                                entities={"goal": {"target_credits": target - float(match[1])}})
        question = "请先设置下学期目标学分，再说明要减少多少学分。"
        return IntentResult(**fields, intent_type="CLARIFY", needs_clarification=True,
                            clarification_question=question,
                            clarification_info=IntentClarification(reason="missing_field", question=question,
                                                                  missing_fields=["target_credits"]))
    previous = next((item.params["value"] for item in context.effective_state if item.key == TARGET), None)
    bounds = dict(previous or {})
    interval = credit_interval(text)
    if interval and interval[2] and credit_range is not None:
        bounds = {"min_credits": interval[0], "max_credits": interval[1]}
    elif match := re.fullmatch(FIXED, text):
        low, high = match.groups()
        bounds = {"min_credits": float(low), "max_credits": float(high or low)}
    elif match := re.fullmatch(PAIR, text) or re.fullmatch(SINGLE, text):
        for modifier, value in zip(match.groups()[::2], match.groups()[1::2]):
            key = "min_credits" if modifier in {"最少", "至少", "最低"} else "max_credits"
            bounds[key] = float(value)
    elif match := re.fullmatch(REMOVE, text):
        if match[1] == "限制":
            bounds.clear()
        else:
            bounds.pop("max_credits" if match[1] == "上限" else "min_credits", None)
    elif credit_range is not None and (not interval or interval[2]):
        bounds.update({key: value for key, value in zip(("min_credits", "max_credits"), credit_range)
                       if value is not None})
    else:
        return None

    fields = dict(intent_type="PLAN_UPDATE", source=source, request_id=context.request_id, prompt_version=prompt_version, model=model)
    if (bounds.get("min_credits", 0) > bounds.get("max_credits", 40)
            or any(not 0 <= value <= 40 for value in bounds.values())):
        question = "最低学分不能高于最高学分。请重新提供区间。"
        return IntentResult(**fields, needs_clarification=True, clarification_question=question,
                            clarification_info=IntentClarification(reason="MISSING_REQUIRED_FIELD",
                                question=question, missing_fields=["credit_bounds"]))
    deltas = []
    if (previous or {}) != bounds:
        operation = ("UPDATE" if previous else "ADD") if bounds else "REMOVE"
        deltas.append(StateDelta(operation=operation, target=TARGET, value=bounds or None,
                                 expected_version=context.state_version))
    return IntentResult(**fields, state_delta=deltas)
