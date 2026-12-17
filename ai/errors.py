"""PathPilot AI 模块错误码（组员1 · D1）。

来源：从 AlgoVerse `backend/app/ai/errors.py` 抽取，保留原有命名与 `AIError` 结构，
按 PathPilot 的学业规划领域补充意图、方案归属与检索三类错误码。

边界（项目书第六节「职责分离」）：
- 组员1 只产出意图、解释与检索结果；
- 白名单校验、状态流转、事务与 HTTP 码映射归组员3；
- 所有错误都必须带可直接展示的 message，detail 中不得出现 API Key。
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class AIError(Exception):
    """统一错误载体。

    注意：**不能声明 frozen=True**。冻结 dataclass 的 `__setattr__` 会拒绝解释器在
    `raise ... from ...`、`contextlib` 重抛等路径上对 `__traceback__` 的赋值，表现为
    `FrozenInstanceError: cannot assign to field '__traceback__'`，把原始错误吞掉。
    D3 引入 `raise AIError(...) from exc` 后该问题在 Python 3.13 上稳定复现。
    """

    code: str
    message: str
    detail: dict[str, Any] = field(default_factory=dict)
    retryable: bool = False

    def __str__(self) -> str:  # pragma: no cover
        return f"[{self.code}] {self.message}"

    def public_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "detail": self.detail,
        }


# ---- 模型调用（沿用 AlgoVerse 命名） ----
NO_CREDENTIAL = "E-QWEN-NO-CREDENTIAL"
REQUEST_TIMEOUT = "E-QWEN-TIMEOUT"
HTTP_ERROR = "E-QWEN-HTTP"
ACCOUNT_UNAVAILABLE = "E-QWEN-ACCOUNT-UNAVAILABLE"
INVALID_JSON = "E-QWEN-INVALID-JSON"
EMPTY_RESPONSE = "E-QWEN-EMPTY-RESPONSE"
# Local turn budget exhausted, as opposed to a single upstream model request timing out.
# Kept separate so internal diagnostics can tell the two 504 causes apart.
TURN_BUDGET = "E-TURN-BUDGET"

# ---- 意图解析与校验 ----
SCHEMA_INVALID = "E-SCHEMA-INVALID"
UNKNOWN_FIELD = "E-SCHEMA-UNKNOWN-FIELD"
UNKNOWN_OPERATION = "E-UNKNOWN-OPERATION"
INTENT_UNPARSEABLE = "E-INTENT-UNPARSEABLE"
AMBIGUOUS_INPUT = "E-AMBIGUOUS-INPUT"
REPAIR_FAILED = "E-REPAIR-FAILED"
PARSE_FAILED = "E-PARSE-FAILED"

# ---- 越权与领域禁令（项目书第十三节风险边界） ----
SCOPE_VIOLATION = "E-SCOPE-VIOLATION"          # 要求代选课、绕过硬约束、伪造学业事实
CROSS_CURRICULUM = "E-CROSS-CURRICULUM"        # 跨届/跨专业混用方案规则

# ---- 培养方案归属（V3 双届隔离） ----
CURRICULUM_UNAVAILABLE = "E-CURRICULUM-UNAVAILABLE"
CURRICULUM_AMBIGUOUS = "E-CURRICULUM-AMBIGUOUS"
PROGRAM_TRACK_REQUIRED = "E-PROGRAM-TRACK-REQUIRED"

# ---- 检索（RAG） ----
INDEX_MISSING = "E-RAG-INDEX-MISSING"
EMBEDDING_UNAVAILABLE = "E-RAG-EMBEDDING-UNAVAILABLE"

# ---- 可解释规划（D6） ----
EXPLANATION_UNGROUNDED = "E-EXPLAIN-UNGROUNDED"      # 解释出现工具结果之外的内容
EXPLANATION_CROSS_COHORT = "E-EXPLAIN-CROSS-COHORT"  # 跨学年推断成文


def ai_error(code: str, message: str, **detail: Any) -> AIError:
    return AIError(code=code, message=message, detail=detail)
