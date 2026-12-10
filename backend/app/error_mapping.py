"""Translate internal failures into a stable, redacted HTTP envelope."""

from ai import errors

from .contracts.v3 import ChatTurnResponse, ErrorDetail

ERROR_MAP = {
    errors.NO_CREDENTIAL: (503, "SERVICE_UNAVAILABLE", "服务器尚未配置 Qwen。请配置 QWEN_BASE_URL、QWEN_MODEL 和 QWEN_API_KEY 后重试。"),
    errors.ACCOUNT_UNAVAILABLE: (503, "SERVICE_UNAVAILABLE", "Qwen 服务因账号账务状态不可用。请恢复模型账号服务后重试。"),
    errors.REQUEST_TIMEOUT: (504, "GATEWAY_TIMEOUT", "模型服务响应超时。"),
    errors.HTTP_ERROR: (502, "UPSTREAM_ERROR", "模型服务连接或响应失败。"),
    errors.INVALID_JSON: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出格式无效。"),
    errors.EMPTY_RESPONSE: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出为空。"),
    errors.SCHEMA_INVALID: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出未通过校验。"),
    errors.UNKNOWN_FIELD: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出包含未知字段。"),
    errors.UNKNOWN_OPERATION: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出操作无效。"),
    errors.INTENT_UNPARSEABLE: (200, "INTENT_CLARIFICATION_REQUIRED", "请补充你希望执行的操作。"),
    errors.AMBIGUOUS_INPUT: (200, "INTENT_CLARIFICATION_REQUIRED", "请澄清当前输入。"),
    errors.REPAIR_FAILED: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出修复失败。"),
    errors.PARSE_FAILED: (502, "UPSTREAM_SCHEMA_INVALID", "模型输出解析失败。"),
    errors.SCOPE_VIOLATION: (403, "FORBIDDEN", "此操作不在允许范围内。"),
    errors.CROSS_CURRICULUM: (409, "CURRICULUM_MISMATCH", "培养方案不匹配。"),
    errors.CURRICULUM_UNAVAILABLE: (409, "CURRICULUM_MISMATCH", "培养方案不可用。"),
    errors.CURRICULUM_AMBIGUOUS: (200, "CURRICULUM_AMBIGUOUS", "请选择具体培养方案。"),
    errors.PROGRAM_TRACK_REQUIRED: (200, "PROGRAM_TRACK_REQUIRED", "请选择培养方向。"),
    errors.INDEX_MISSING: (503, "SERVICE_UNAVAILABLE", "检索服务暂不可用。"),
    errors.EMBEDDING_UNAVAILABLE: (503, "SERVICE_UNAVAILABLE", "检索服务暂不可用。"),
    "REQUEST_MISMATCH": (409, "CONTEXT_CONFLICT", "会话上下文冲突。"),
    "STATE_VERSION_CONFLICT": (409, "STATE_VERSION_CONFLICT", "状态已更新，请重试。"),
}


def public_failure(internal_code: str, request_id: str) -> tuple[int, ChatTurnResponse]:
    status, code, message = ERROR_MAP.get(
        internal_code, (502, "UPSTREAM_ERROR", "上游服务返回异常。"),
    )
    return status, ChatTurnResponse(
        request_id=request_id, status="clarify" if status == 200 else "error",
        curriculum=None, coverage="PENDING", source="system", message=message,
        clarification=message if status == 200 else None,
        error=ErrorDetail(code=code, message=message),
    )
