import json
from pathlib import Path

from fastapi import FastAPI

from .contracts.v3 import ChatTurnRequest, ChatTurnResponse, CurriculumKey

app = FastAPI(title="PathPilot", version="3.0.0")
fixture = Path(__file__).resolve().parents[2] / "data/fixtures/curricula.json"
curricula = [CurriculumKey(**item) for item in json.loads(fixture.read_text(encoding="utf-8"))]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/curricula", response_model=list[CurriculumKey])
def list_curricula():
    return curricula


@app.post("/chat/turn", response_model=ChatTurnResponse)
def chat_turn(turn: ChatTurnRequest):
    if turn.curriculum is None or turn.curriculum not in curricula:
        return ChatTurnResponse(
            status="clarify", curriculum=None, coverage="PENDING",
            message="请选择已登记的年级、专业、培养方向和方案版本。",
        )
    return ChatTurnResponse(
        status="mock", curriculum=turn.curriculum, coverage="PENDING",
        message="已收到消息。当前使用演示数据，暂无学分核算或规划结果。",
    )
