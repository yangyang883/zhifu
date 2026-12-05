"""intent-v1 到公共契约的投影适配层。

只依赖 `ai.intent_schema` 与 `backend.app.contracts.v3`，不反向依赖。
"""

from ai.adapters.to_v3 import (
    OPERATION_TO_V3,
    V3Projection,
    assert_v3_compatible,
    project_to_v3,
)

__all__ = [
    "OPERATION_TO_V3",
    "V3Projection",
    "assert_v3_compatible",
    "project_to_v3",
]
