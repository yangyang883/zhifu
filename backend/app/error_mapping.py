"""Translate internal failures into a stable, redacted HTTP envelope."""

import logging

from ai import errors

from .contracts.v3 import ChatTurnResponse, ErrorDetail

# Public codes stay stable for the frontend contract. Internal diagnostics keep
# the finer distinction (which code, which business stage, whether a retry is
# safe) in a redacted log line only; no prompt, tool result or key is logged.
ERROR_MAP = {
    errors.NO_CREDENTIAL: (503, "SERVICE_UNAVAILABLE", "服务还没配置好模型，需要管理员处理。"),
    errors.ACCOUNT_UNAVAILABLE: (503, "SERVICE_UNAVAILABLE", "模型账号服务暂不可用，请稍后再试或联系管理员。"),
    errors.REQUEST_TIMEOUT: (504, "GATEWAY_TIMEOUT", "模型回复超时了，可以直接重试。"),
    errors.TURN_BUDGET: (504, "GATEWAY_TIMEOUT", "这轮处理时间用完了，部分结果还没完成，可以直接重试。"),
    errors.HTTP_ERROR: (502, "UPSTREAM_ERROR", "模型服务暂时连不上，请稍后重试。"),
    errors.INVALID_JSON: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过格式校验，请再试一次。"),
    errors.EMPTY_RESPONSE: (502, "UPSTREAM_SCHEMA_INVALID", "这次没有拿到回复内容，请再试一次。"),
    errors.SCHEMA_INVALID: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过校验，请再试一次。"),
    errors.UNKNOWN_FIELD: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过校验，请再试一次。"),
    errors.UNKNOWN_OPERATION: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过校验，请再试一次。"),
    errors.INTENT_UNPARSEABLE: (200, "INTENT_CLARIFICATION_REQUIRED", "请补充你希望执行的操作。"),
    errors.AMBIGUOUS_INPUT: (200, "INTENT_CLARIFICATION_REQUIRED", "请澄清当前输入。"),
    errors.REPAIR_FAILED: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过校验，请再试一次。"),
    errors.PARSE_FAILED: (502, "UPSTREAM_SCHEMA_INVALID", "这次回复没能通过校验，请再试一次。"),
    errors.SCOPE_VIOLATION: (403, "FORBIDDEN", "此操作不在允许范围内。"),
    errors.CROSS_CURRICULUM: (409, "CURRICULUM_MISMATCH", "培养方案不匹配。"),
    errors.CURRICULUM_UNAVAILABLE: (409, "CURRICULUM_MISMATCH", "培养方案不可用。"),
    errors.CURRICULUM_AMBIGUOUS: (200, "CURRICULUM_AMBIGUOUS", "请选择具体培养方案。"),
    errors.PROGRAM_TRACK_REQUIRED: (200, "PROGRAM_TRACK_REQUIRED", "请选择培养方向。"),
    errors.INDEX_MISSING: (503, "SERVICE_UNAVAILABLE", "检索服务暂不可用，请稍后重试。"),
    errors.EMBEDDING_UNAVAILABLE: (503, "SERVICE_UNAVAILABLE", "检索服务暂不可用，请稍后重试。"),
    "REQUEST_MISMATCH": (409, "CONTEXT_CONFLICT", "会话上下文冲突。"),
    "STATE_VERSION_CONFLICT": (409, "STATE_VERSION_CONFLICT", "状态已更新，请重试。"),
}

# Redacted classification for internal diagnostics only. Each of the upstream
# failure kinds keeps a distinct label even when they share one public 502 code.
DIAGNOSIS = {
    errors.REQUEST_TIMEOUT: "upstream_request_timeout",
    errors.TURN_BUDGET: "turn_budget_exhausted",
    errors.HTTP_ERROR: "upstream_connection",
    errors.INVALID_JSON: "json_parse_failed",
    errors.EMPTY_RESPONSE: "empty_model_content",
    errors.SCHEMA_INVALID: "schema_validation_failed",
    errors.UNKNOWN_FIELD: "unknown_field",
    errors.UNKNOWN_OPERATION: "unknown_operation",
    errors.REPAIR_FAILED: "format_repair_failed",
    errors.PARSE_FAILED: "local_protocol_parse_failed",
    errors.NO_CREDENTIAL: "missing_credentials",
    errors.ACCOUNT_UNAVAILABLE: "upstream_account",
    errors.SCOPE_VIOLATION: "local_scope_violation",
    errors.CROSS_CURRICULUM: "local_scope_violation",
}

log = logging.getLogger(__name__)


def public_failure(internal_code: str, request_id: str, detail: dict | None = None) -> tuple[int, ChatTurnResponse]:
    status, code, message = ERROR_MAP.get(
        internal_code, (502, "UPSTREAM_ERROR", "服务暂时出现异常，请稍后重试。"),
    )
    stage = (detail or {}).get("stage") or ""
    # Only the classification, stage and public code are logged; never the body.
    log.info("public_failure request=%s class=%s public=%s status=%s stage=%s retryable=%s",
             request_id, DIAGNOSIS.get(internal_code, "unclassified"), code, status,
             stage, status in (502, 503, 504) and code != "SERVICE_UNAVAILABLE")
    return status, ChatTurnResponse(
        request_id=request_id, status="clarify" if status == 200 else "error",
        curriculum=None, coverage="PENDING", source="system", message=message,
        clarification=message if status == 200 else None,
        error=ErrorDetail(code=code, message=message),
    )
