"""意图 Prompt 包：每个文件对应一个可冻结的提示词版本。

约定：新增版本另起文件（`pathpilot_v1_2.py`），不改旧文件。旧版本要留着，
因为 D9 的多轮数据集与 D10 的冻结证据需要能复现「当时用的是哪一版」。
**版本一旦冻结，就不再跟随 `ai.intent_schema.PROMPT_VERSION` 漂移。**

本文件导出的 `PROMPT_VERSION` / `build_messages` 等一律指向**当前最新版**；
历史版本用 `from ai.prompts import pathpilot_v1` 显式取。
"""

from ai.prompts import pathpilot_v1, pathpilot_v1_1, pathpilot_v1_2
from ai.prompts.pathpilot_v1_2 import (
    PROMPT_FINGERPRINT,
    PROMPT_VERSION,
    assert_operation_payload,
    build_messages,
    describe,
    render_clarification,
    render_curriculum_hint,
    render_turn_context,
)

#: 当前最新版本模块；下游要拿"最新提示词"时用它，不要硬编码文件名。
LATEST = pathpilot_v1_2

__all__ = [
    "LATEST",
    "PROMPT_FINGERPRINT",
    "PROMPT_VERSION",
    "assert_operation_payload",
    "build_messages",
    "describe",
    "pathpilot_v1",
    "pathpilot_v1_1",
    "pathpilot_v1_2",
    "render_clarification",
    "render_curriculum_hint",
    "render_turn_context",
]
