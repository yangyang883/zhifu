"""Opt-in progress and reviewed answer streaming for the local workbench."""
import asyncio
import json
from contextvars import ContextVar

from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .academic_agent import TOOL_FACTS

_report = ContextVar("turn_progress", default=None)


def report(stage):
    publish = _report.get()
    if publish:
        publish(stage)


def report_tool(name):
    label = TOOL_FACTS.get(name) or {
        "recommend_courses": "个性化课程推荐", "academic_pathway": "发展路线",
        "academic_risk": "学业风险", "search_policies": "学校政策",
        "propose_action": "操作权限",
    }.get(name)
    if label:
        report("正在核对" + label)


def encode(event):
    return json.dumps(event, ensure_ascii=False) + "\n"


def stream_turn(run):
    async def events():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()

        def execute():
            token = _report.set(lambda stage: loop.call_soon_threadsafe(queue.put_nowait, stage))
            try:
                return run()
            finally:
                _report.reset(token)
                loop.call_soon_threadsafe(queue.put_nowait, None)

        task = asyncio.create_task(run_in_threadpool(execute))
        try:
            yield encode({"stage": "正在读取本次会话"})
            while (stage := await queue.get()) is not None:
                yield encode({"stage": stage})
            result = await task
            if isinstance(result, JSONResponse):
                yield encode({"failure": json.loads(result.body), "status": result.status_code})
                return
            body = result.model_dump(mode="json")
            if (result.source == "qwen" and result.status == "ok" and not result.memory_candidates
                    and not (result.intent and result.intent.business_action)
                    and not result.message.startswith("请回复「确认 ")):
                # Only stream display text after grounding, review and the transaction commit.
                for offset in range(0, len(result.message), 48):
                    yield encode({"text": result.message[offset:offset + 48]})
            yield encode({"result": body})
        except HTTPException as exc:
            yield encode({"failure": {"message": exc.detail}, "status": exc.status_code})
        except Exception:
            yield encode({"failure": {"message": "回复中断，请刷新会话核对操作状态。"}, "status": 500})
        finally:
            if not task.done():
                task.add_done_callback(lambda done: None if done.cancelled() else done.exception())

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
