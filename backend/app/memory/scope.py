from ..contracts.v3 import ChatContext, Memory


def is_effective(memory: Memory, context: ChatContext, *, simulated: bool) -> bool:
    """Only confirmed preferences are currently eligible for formal planning."""
    return (
        context.profile is not None and context.profile.student_id == memory.student_id
        and memory.status == "confirmed" and memory.category == "long_term"
        and memory.source != "mock" and not simulated
        and (memory.curriculum is None or memory.curriculum == context.curriculum)
    )
