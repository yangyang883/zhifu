import json
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from ai.errors import AIError

from .contracts.v3 import ChatTurnRequest, ChatTurnResponse, CurriculumKey, ErrorDetail
from .curriculum_resolver import resolve_curriculum
from .error_mapping import public_failure

app = FastAPI(title="PathPilot", version="3.0.0")
fixture = Path(__file__).resolve().parents[2] / "data/fixtures/curricula.json"
curricula = [CurriculumKey(**item) for item in json.loads(fixture.read_text(encoding="utf-8"))]


@app.get("/health")
def health():
    return {"status": "ok", "service": "PathPilot", "contract_version": "v3"}


@app.get("/curricula", response_model=list[CurriculumKey])
def list_curricula():
    return curricula


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    if request.url.path.rstrip("/") != "/chat/turn":
        return await request_validation_exception_handler(request, exc)
    error = ChatTurnResponse(
        request_id=uuid4().hex, status="error", curriculum=None, coverage="PENDING",
        message="请求格式不合法，请检查 message 和培养方案字段。",
        error=ErrorDetail(code="INVALID_REQUEST", message="请求格式不合法。"),
    )
    return JSONResponse(status_code=422, content=error.model_dump(mode="json"))


@app.exception_handler(AIError)
async def ai_error_response(request: Request, exc: AIError):
    status, response = public_failure(exc.code, getattr(request.state, "request_id", None) or uuid4().hex, exc.detail)
    return JSONResponse(status_code=status, content=response.model_dump(mode="json"))


@app.post("/chat/turn", response_model=ChatTurnResponse,
          responses={
              422: {"model": ChatTurnResponse, "description": "Unprocessable Entity"},
              **{code: {"model": ChatTurnResponse} for code in (403, 409, 502, 503, 504)},
          })
def chat_turn(turn: ChatTurnRequest, request: Request):
    request_id = uuid4().hex
    request.state.request_id = request_id
    curriculum, problem = resolve_curriculum(turn.curriculum, curricula)
    if problem is not None:
        question = {
            "CURRICULUM_REQUIRED": "请选择已登记的培养方案。",
            "CURRICULUM_AMBIGUOUS": "有多个候选方案，请补充年级、专业、方向或版本。",
            "CURRICULUM_NOT_FOUND": "没有符合条件的培养方案，请核对输入。",
            "CURRICULUM_MISMATCH": "方案编号与其他字段冲突，请核对输入。",
            "PROGRAM_TRACK_REQUIRED": "请选择培养方向后再继续。",
        }[problem]
        return ChatTurnResponse(
            request_id=request_id, session_id=turn.session_id,
            status="clarify", curriculum=None, coverage="PENDING",
            message=question, clarification=question,
            error=ErrorDetail(code=problem, message=question),
        )
    return ChatTurnResponse(
        request_id=request_id, session_id=turn.session_id,
        status="mock", curriculum=curriculum, coverage="PENDING",
        message="已收到消息。当前使用演示数据，暂无学分核算或规划结果。",
    )
