"""Structured long-term preferences shared by persistence and context projection."""
import json

from ai.intent_schema import ConstraintKey


def preference(content):
    try:
        value = json.loads(content)
    except (ValueError, TypeError):
        return None
    if not isinstance(value, dict):
        return None
    key = value.get("key") or value.get("preference_key")
    params = value.get("params")
    if not isinstance(key, str) or key not in {item.value for item in ConstraintKey} or not isinstance(params, dict):
        return None
    if key == "preferred_course_groups":
        groups = params.get("value")
        return (key, params) if isinstance(groups, list) and groups and all(
            isinstance(group, str) and group.strip() for group in groups
        ) else None
    if any(type(item) not in (str, int, bool, float) for item in params.values()):
        return None
    if key in {"avoid_early_class", "avoid_friday"}:
        params = {"value": True, **params}
    return key, params
