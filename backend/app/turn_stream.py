"""Opt-in progress and reviewed answer streaming for the local workbench."""
import asyncio
import json
from contextvars import ContextVar
from time import perf_counter

from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .academic_agent import TOOL_FACTS

sheet_edit = ContextVar("sheet_edit", default=None)
turn_cards = ContextVar("turn_cards", default=None)
course_draft = ContextVar("course_draft", default=None)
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


def stream_turn(run, *, open_sheet=False):
    async def events():
        queue = asyncio.Queue()
        loop = asyncio.get_running_loop()
        started_at = perf_counter()

        cards = {}
        drafts = []
        edit = {} if open_sheet else None

        counts = []
        def execute():
            from ai.provider import completion_counter
            count_token = completion_counter.set(counts)
            card_token = turn_cards.set(cards)
            edit_token = sheet_edit.set(edit)
            draft_token = course_draft.set(drafts)
            token = _report.set(lambda stage: loop.call_soon_threadsafe(queue.put_nowait, stage))
            try:
                return run()
            finally:
                completion_counter.reset(count_token)
                turn_cards.reset(card_token)
                sheet_edit.reset(edit_token)
                course_draft.reset(draft_token)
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
            event = {"result": body, "model_calls":len(counts)}
            if drafts and result.status == "ok" and result.source == "qwen" and not result.memory_candidates and not result.planning:
                event["course_draft"] = drafts
            if edit and result.status == "ok" and result.source == "qwen":
                event["sheet_status"] = edit["status"]
            if (cards and result.status == "ok" and result.source == "qwen" and not result.memory_candidates
                    and not (result.intent and result.intent.business_action) and result.request_id == cards["request"]):
                measured = [v for v in counts if isinstance(v,dict)]
                stages = []
                for v in measured:
                    stages.append({"stage":v.get("stage") or v["kind"],
                                   "ms":v["ms"], "tokens":v.get("tokens"),
                                   "prompt":v.get("prompt_tokens"), "completion":v.get("completion_tokens")})
                cards["metrics"] = {"calls":len(counts), "measured":len(measured),
                                    "tokens":sum(v["tokens"] for v in measured if v["tokens"] is not None),
                                    "with_tokens":sum(v["tokens"] is not None for v in measured),
                                    "model_ms":sum(v["ms"] for v in measured),
                                    "stream_ms":round((perf_counter() - started_at) * 1000),
                                    "stages":stages}
                event["cards"] = cards
                import logging
                logging.getLogger("backend.app.turn_stream").info(
                    "agent_model_usage request=%s calls=%d tokens=%d model_ms=%d stages=%s",
                    cards.get("request"), len(counts),
                    cards["metrics"]["tokens"], cards["metrics"]["model_ms"],
                    ",".join(f"{s['stage']}:{s['ms']}" for s in stages))
            yield encode(event)
        except HTTPException as exc:
            yield encode({"failure": {"message": exc.detail}, "status": exc.status_code})
        except Exception as exc:
            import logging
            import traceback
            tail = traceback.extract_tb(exc.__traceback__)[-1:]
            logging.getLogger(__name__).error("turn_stream_failed error=%s frame=%s",
                type(exc).__name__, [(f.name, f.lineno) for f in tail])
            yield encode({"failure": {"message": "回复中断，请刷新会话核对操作状态。"}, "status": 500})
        finally:
            if not task.done():
                task.add_done_callback(lambda done: None if done.cancelled() else done.exception())

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
