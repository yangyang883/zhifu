"""意图 Prompt 包：每个文件对应一个可冻结的提示词版本。

约定：新增版本另起文件（`pathpilot_v2.py`），不改旧文件。旧版本要留着，
因为 D9 的多轮数据集与 D10 的冻结证据需要能复现「当时用的是哪一版」。
"""

from ai.prompts.pathpilot_v1 import (
    PROMPT_FINGERPRINT,
    PROMPT_VERSION,
    assert_operation_payload,
    build_messages,
    describe,
    render_clarification,
)

__all__ = [
    "PROMPT_FINGERPRINT",
    "PROMPT_VERSION",
    "assert_operation_payload",
    "build_messages",
    "describe",
    "render_clarification",
]
