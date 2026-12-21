"""Trusted-session D04 orchestration over an injected RC4 intent parser."""
from datetime import datetime, timezone
from time import time
import logging
import re

from ai.errors import AIError
from ai.explain import explain_planning
from uuid import uuid4

from pydantic import ValidationError

from .catalog_activation import catalog_binding_status
from .chat_context import ChatContextBuilder
from .contracts.v3 import (
    ACTION_TYPES, BusinessAction, ChatTurnResponse, CurriculumSelector, ErrorDetail,
    IntentClarification, IntentResult,
)
from .conversation import ConversationRepository
from .curriculum_resolver import CurriculumResolver
from .db.connection import ConflictError, ScopeError
from .db.repository import CurriculumRepository, SessionRepository
from .db.transactions import transaction
from .memory.classifier import classify_memory
from .memory.service import MemoryService
from .intent_gateway import credit_preference_intent
from .memory.lifecycle import ACTIONS as MEMORY_ACTIONS, MemoryLifecycle
from .formal_actions import FormalActions, OPERATIONS as FORMAL_ACTIONS
from .plan_candidates import candidates_enabled, check_confirmation, create_draft_plan, store_candidates

log = logging.getLogger(__name__)

WRITABLE = {
    "goal.target_credits", "goal.horizon", "constraints.credit_bounds",
    "constraints.avoid_early_class", "constraints.avoid_friday",
    "preferences.avoid_early_morning", "preferences.prefer_free_friday",
}
TARGETS = set(CurriculumSelector.model_fields) | {"major_name"}
QUESTIONS = {
    "cohort": "请确认目标方案的入学年级。",
    "major_code": "请提供目录中的目标专业编码。",
    "program_track": "请确认目标培养方向。",
    "curriculum_version": "请确认目标培养方案版本。",
}


def apply_deltas(state, deltas, version):
    updated = dict(state)
    for delta in deltas:
        if delta.target not in WRITABLE:
            raise ScopeError("State field is not writable")
        if delta.expected_version != version:
            raise ConflictError("State delta version changed")
        if delta.operation == "ADD" and delta.target in updated:
            raise ConflictError("State field already exists")
        if delta.operation in ("UPDATE", "REMOVE") and delta.target not in updated:
            raise ConflictError("State field does not exist")
        if delta.operation == "REMOVE":
            del updated[delta.target]
        elif delta.operation in ("ADD", "UPDATE"):
            updated[delta.target] = delta.value
    return updated


class AgentOrchestrator:
    def __init__(self, db, parse, *, major_aliases=None, planning=None, save_board=None, agent=None):
        self.db = db
        self.parse = parse
        self.agent = agent
        self.planning = planning
        self.save_board = save_board
        self.aliases = major_aliases or {}
        self.conversations = ConversationRepository(db)
        self.contexts = ChatContextBuilder(db)
        self.resolver = CurriculumResolver(db)
        self.lifecycle = MemoryLifecycle(db)
        self.formal = FormalActions(db)

    def _switch(self, intent, context, pending):
        allowed_reasons = {None, "CURRICULUM_TARGET_UNRESOLVED", "TARGET_CONFIRMATION_REQUIRED"}
        reason = intent.clarification_info.reason if intent.clarification_info else None
        if intent.error_code or reason not in allowed_reasons:
            return intent, None
        parts = dict(pending["target"]) if pending else {}
        entities = intent.entities
        proposed = entities.get("curriculum")
        if isinstance(proposed, dict):
            entities = proposed | entities
        for name in TARGETS:
            if entities.get(name) is not None and (not pending or name == pending["field"]) and name not in parts:
                parts[name] = entities[name]
        selector = {name: value for name, value in parts.items() if name != "major_name"}
        if "major_code" not in selector and isinstance(parts.get("major_name"), str):
            alias = self.aliases.get((selector.get("cohort"), parts["major_name"]))
            if alias:
                selector["major_code"] = alias
        code = "CURRICULUM_REQUIRED"
        field = "cohort" if selector.get("cohort") is None else "major_code"
        if selector.get("cohort") is not None and (selector.get("major_code") or selector.get("curriculum_id")):
            try:
                target = CurriculumSelector.model_validate(selector)
            except ValidationError:
                resolution = None
                code = "CURRICULUM_NOT_FOUND"
            else:
                resolution = self.resolver.resolve(context.student_id, target)
                code = resolution.code
            row = (CurriculumRepository(self.db).find(resolution.curriculum)
                   if resolution and resolution.curriculum else None)
            if row and (
                resolution.simulated and intent.source == "mock" or
                catalog_binding_status(self.db, resolution.curriculum, row["id"]) is True
            ):
                return IntentResult.model_validate(intent.model_dump() | {
                    "intent_type": "SWITCH_CURRICULUM", "read_only": False,
                    "business_action": BusinessAction(action="SWITCH_CURRICULUM",
                                                     curriculum=resolution.curriculum),
                    "needs_clarification": False, "clarification_question": None,
                    "clarification_info": None, "state_delta": [], "requires_confirmation": True,
                }), None
            field = "program_track" if code == "PROGRAM_TRACK_REQUIRED" else "curriculum_version"
        question = QUESTIONS[field] if code in (
            "CURRICULUM_REQUIRED", "PROGRAM_TRACK_REQUIRED", "CURRICULUM_AMBIGUOUS"
        ) else "当前目录没有可核实且适用的目标培养方案。请重新提供目标。"
        info = IntentClarification(reason=code or "CURRICULUM_TARGET_UNRESOLVED",
                                   question=question, missing_fields=[field])
        waiting = {"target": parts, "field": field, "question": question,
                   "state_version": context.state_version, "expires_at": time() + 900} if code in (
                       "CURRICULUM_REQUIRED", "PROGRAM_TRACK_REQUIRED", "CURRICULUM_AMBIGUOUS"
                   ) else None
        return IntentResult.model_validate(intent.model_dump() | {
            "intent_type": "SWITCH_CURRICULUM", "business_action": None, "state_delta": [],
            "needs_clarification": True, "clarification_question": question, "clarification_info": info,
        }), waiting

    def turn(self, *, trusted_student_id, session_id, message, expected_state_version):
        if not message.strip() or len(message) > 4000:
            raise ValueError("Turn text must contain 1 to 4000 characters")
        identity = dict(trusted_student_id=trusted_student_id, session_id=session_id)
        words = message.strip().split()
        token = words[1] if len(words) == 2 and words[0] == "确认" else None
        receipt = self.formal.receipt(trusted_student_id, session_id, token)
        if receipt is not None:
            return receipt
        context = self.contexts.build(**identity, request_id=uuid4().hex)
        if token and self.lifecycle.enabled() and self.lifecycle.receipt(context, token):
            return self._memory_response(context, "该记忆操作已处理。")
        if context.state_version != expected_state_version:
            raise ConflictError("Student state version changed")
        session = SessionRepository(self.db).get(trusted_student_id, session_id)
        key_id = session["curriculum_fk"]
        revision, state, history, pending = self.conversations.get(trusted_student_id, session_id, key_id)
        if revision != context.turn_index:
            raise ConflictError("Conversation revision changed")
        if token and pending and pending.get("operation") in FORMAL_ACTIONS:
            with transaction(self.db, immediate=True):
                receipt = self.formal.receipt(trusted_student_id, session_id, token)
                if receipt is not None:
                    return receipt
                current = self.contexts.build(**identity, request_id=context.request_id)
                if (current.state_version != context.state_version or current.curriculum != context.curriculum
                        or current.turn_index != revision):
                    raise ConflictError("Formal authorization context changed")
                response = self.formal.execute(current, key_id, pending, token)
                history.extend([{"role": "user", "text": "授权正式操作", "turn_index": revision},
                                {"role": "assistant", "text": response.message, "turn_index": revision}])
                self.conversations.save(trusted_student_id, session_id, key_id, revision, state, history, None)
                return response
        if token and self.lifecycle.enabled():
            with transaction(self.db, immediate=True):
                current = self.contexts.build(**identity, request_id=context.request_id)
                if self.lifecycle.receipt(current, token):
                    return self._memory_response(current, "该记忆操作已处理。")
                if (current.state_version != context.state_version or current.curriculum != context.curriculum
                        or current.turn_index != revision):
                    raise ConflictError("Memory authorization context changed")
                self.lifecycle.execute(current, key_id, pending, token)
                note = "记忆已确认。" if pending["operation"] == "CONFIRM_MEMORY" else "记忆已删除。"
                history.extend([{"role": "user", "text": "确认记忆操作", "turn_index": revision},
                                {"role": "assistant", "text": note, "turn_index": revision}])
                self.conversations.save(trusted_student_id, session_id, key_id, revision, state, history, None)
            return self._memory_response(context, note)
        if pending and pending["state_version"] != context.state_version:
            pending = None
        if pending and message.strip() in {"取消", "取消切换", "取消操作"}:
            note = ("已取消待确认操作。" if pending.get("operation") else "已取消待澄清的培养方案切换。")
            history.extend([{"role": "user", "text": message, "turn_index": revision},
                            {"role": "assistant", "text": note, "turn_index": revision}])
            with transaction(self.db, immediate=True):
                current = self.contexts.build(**identity, request_id=context.request_id)
                if current.state_version != context.state_version or current.curriculum != context.curriculum:
                    raise ConflictError("Student state version or curriculum changed")
                self.conversations.save(trusted_student_id, session_id, key_id, revision, state, history, None)
            if context.curriculum is None:
                return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                    status="clarify", curriculum=None, message=note, clarification=note,
                    error=ErrorDetail(code="INTENT_CLARIFICATION_REQUIRED", message=note))
            return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                status="ok", curriculum=context.curriculum, student_id=trusted_student_id,
                session_id=session_id, message=note)
        candidate_command = re.fullmatch(r"申请确认规划 ([A-Za-z0-9:_-]{1,180})", message.strip())
        academic = self.agent(message, context, state) if self.agent and not candidate_command else None
        candidate_id = (candidate_command[1] if candidate_command
                        else academic.candidate_id if academic and academic.action == "CONFIRM_PLAN" else None)
        if candidate_id and self.formal.enabled():
            native = None
            intent = None
            action = BusinessAction(action="CONFIRM_PLAN", target_id=candidate_id,
                                    target_version=1, curriculum=context.curriculum)
        elif academic and not academic.action:
            native, intent = None, academic.intent
        else:
            parsed = None
            if academic and academic.action == "MEMORY_CANDIDATE" and academic.intent.source == "qwen":
                parsed = credit_preference_intent(message, context, academic.intent)
            if parsed is None:
                parsed = self.parse(message, context)
            native, intent = parsed if isinstance(parsed, tuple) else (None, parsed)
            intent = IntentResult.model_validate(intent)
            if academic:
                allowed = {
                    "MEMORY_CANDIDATE": {"PREFERENCE_UPDATE"},
                    "UPDATE_CONSTRAINTS": {"PLAN_CREATE", "PLAN_UPDATE", "PREFERENCE_UPDATE"},
                }.get(academic.action, {academic.action})
                if intent.intent_type not in allowed | {"CLARIFY"}:
                    question = "请说明你要操作的具体对象或偏好条件。"
                    native, intent = None, IntentResult.model_validate(academic.intent.model_dump() | {
                        "intent_type": "CLARIFY", "needs_clarification": True, "clarification_question": question,
                    })
                elif intent.error_code:
                    native = None
                elif academic.action == "MEMORY_CANDIDATE":
                    intent = intent.model_copy(update={"read_only": True, "state_delta": []})
                else:
                    native = None
        if intent is None:
            # RC4 system responses carry the human-facing authorization message; the proposal stays in server state.
            proposal = self.formal.propose(context, key_id, action)
            with transaction(self.db, immediate=True):
                current = self.contexts.build(**identity, request_id=context.request_id)
                if current.state_version != context.state_version or current.curriculum != context.curriculum:
                    raise ConflictError("Student state version or curriculum changed")
                history.extend([{"role": "user", "text": message, "turn_index": revision},
                                {"role": "assistant", "text": "已生成正式规划确认提案。", "turn_index": revision}])
                self.conversations.save(trusted_student_id, session_id, key_id, revision, state, history, proposal)
            return self._memory_response(context, f"请回复「确认 {proposal['token']}」授权本次正式操作。")
        read_only_agent = academic is not None and intent is academic.intent
        if intent.request_id not in (None, context.request_id):
            raise ScopeError("Intent belongs to a different request")
        if self.planning is not None and intent.business_action is not None and intent.business_action.action in {
            "CONFIRM_PLAN", "ROLLBACK_PLAN",
        }:
            if intent.business_action.action == "CONFIRM_PLAN":
                check_confirmation(self.db, context, key_id, intent.business_action)
            if not self.formal.enabled():
                raise ScopeError("No authorized persisted planner candidate is available for this action")
        classification = None
        if native is not None and context.curriculum is not None:
            classification = classify_memory(native, context, datetime.now(timezone.utc))
        prior_pending = pending if read_only_agent else None
        if pending and pending.get("operation"):
            pending = None
        if intent.intent_type == "SWITCH_CURRICULUM" or (
            pending and pending["field"] in intent.entities and intent.intent_type in {"CLARIFY", "PROFILE_SETUP"}
        ):
            intent, pending = self._switch(intent, context, pending)
        else:
            pending = None

        deltas = []
        if (context.curriculum is not None and not intent.needs_clarification
                and not intent.error_code and not intent.read_only and not intent.requires_confirmation
                and intent.intent_type not in ACTION_TYPES | {"SCENARIO_SIMULATION"}
                and all(item.scope == "current_plan" for item in intent.constraints)
                and (classification is None or classification.status != "CLARIFY")):
            deltas = [item for item in intent.state_delta if item.operation != "CLARIFY"]
        updated = apply_deltas(state, deltas, context.state_version)
        question = intent.clarification_question
        common = dict(request_id=context.request_id, source=intent.source, coverage="PENDING")
        if intent.error_code:
            response = ChatTurnResponse(**(common | {"source": "system"}), status="error", curriculum=None,
                message="解析未完成。", error=ErrorDetail(code="UPSTREAM_ERROR", message="解析未完成。"),
                )
        elif question or context.curriculum is None:
            question = question or "请先绑定当前培养方案。"
            public_intent = intent if intent.needs_clarification else None
            if public_intent is None and intent.source == "qwen":
                common["source"] = "system"
            response = ChatTurnResponse(**common, status="clarify", curriculum=None,
                message=question, clarification=question, intent=public_intent,
                error=ErrorDetail(code="INTENT_CLARIFICATION_REQUIRED", message=question))
        else:
            if (self.lifecycle.enabled() and intent.business_action is not None
                    and intent.business_action.action in MEMORY_ACTIONS):
                pending = self.lifecycle.propose(intent.business_action, context, key_id)
            if (self.formal.enabled() and intent.source == "qwen" and intent.business_action
                    and intent.business_action.action in FORMAL_ACTIONS):
                pending = self.formal.propose(context, key_id, intent.business_action)
            message_out = ("请确认操作提案。" if intent.business_action else
                           "已更新规划条件。" if deltas else "已记录本轮请求。")
            response = ChatTurnResponse(**common, status="ok", curriculum=context.curriculum,
                student_id=trusted_student_id, session_id=session_id, message=message_out,
                intent=intent, state_delta=deltas)

        if response.status == "ok" and academic and academic.message:
            note = (academic.message if read_only_agent else academic.message + "\n\n" + response.message)
            response = response.model_copy(update={"message": note})
        if pending and pending.get("operation"):
            response = response.model_copy(update={
                "message": f"请回复「确认 {pending['token']}」授权本次"
                           f"{'正式' if pending['operation'] in FORMAL_ACTIONS else '记忆'}操作。",
            })
        if response.status == "ok" and academic and (academic.audit or academic.planning):
            payload = academic.planning
            if payload is not None and candidates_enabled(self.db):
                from .turn_stream import turn_cards
                ids = {c.candidate_id: f"{context.request_id}:{c.candidate_id}" for c in payload.plan_candidates}
                payload = payload.model_copy(update={"plan_candidates": [
                    c.model_copy(update={"candidate_id": ids[c.candidate_id]}) for c in payload.plan_candidates
                ]})
                cards = turn_cards.get()
                if cards and cards.get("request")==context.request_id and cards.get("basis"):
                    basis = cards["basis"]
                    basis["candidates"] = [{**row, "id":ids[row["id"]]} for row in basis.get("candidates", [])
                                           if row.get("id") in ids]
            response = ChatTurnResponse.model_validate(response.model_dump() | {
                "planning": payload, "audit": academic.audit,
                "coverage": academic.audit.coverage if academic.audit else "PENDING",
            })
        elif (not read_only_agent and self.planning is not None and response.status == "ok"
                and intent.intent_type in {"PLAN_CREATE", "PLAN_UPDATE", "SCENARIO_SIMULATION", "CREDIT_AUDIT"}):
            from .audit_workflow import audit_workflow
            from .planning_workflow import audit_unavailable

            audit = audit_workflow(self.db, context, intent)
            payload = (self.planning(self.db, context, intent, updated, audit=audit)
                       if intent.intent_type != "CREDIT_AUDIT" else None)
            if payload is not None and candidates_enabled(self.db):
                payload = payload.model_copy(update={"plan_candidates": [
                    candidate.model_copy(update={"candidate_id": f"{context.request_id}:{candidate.candidate_id}",
                                                 "is_simulated": payload.is_simulated or candidate.is_simulated})
                    for candidate in payload.plan_candidates
                ]})
            response = ChatTurnResponse.model_validate(response.model_dump() | {
                "planning": payload, "audit": audit,
                "coverage": audit.coverage if audit else "PENDING",
                "issues": [] if audit else [audit_unavailable(context.curriculum)],
                "message": "规划求解已运行，毕业审核待核验。" if payload else "毕业审核待核验。",
            })

        history_note = ("已生成待授权操作提案。" if pending and pending.get("operation") else response.message)
        history.extend([{"role": "user", "text": message, "turn_index": revision},
                        {"role": "assistant", "text": history_note[:4000], "turn_index": revision}])
        with transaction(self.db, immediate=True):
            current = self.contexts.build(**identity, request_id=context.request_id)
            if current.state_version != context.state_version or current.curriculum != context.curriculum:
                raise ConflictError("Student state version or curriculum changed")
            if deltas:
                changed = self.db.execute(
                    "UPDATE students SET state_version=state_version+1 WHERE student_id=? AND state_version=?",
                    (trusted_student_id, context.state_version),
                )
                if changed.rowcount != 1:
                    raise ConflictError("Student state version changed")
            if classification and response.status == "ok" and intent.intent_type not in ACTION_TYPES:
                service = MemoryService(self.db)
                service.persist_candidates(context, classification)
                if self.lifecycle.enabled():
                    saved = [candidate.memory for candidate in classification.candidates
                             if candidate.memory.category in {"long_term", "fact"}
                             and service.memories.get(trusted_student_id, candidate.memory.memory_id,
                                                      key=candidate.memory.curriculum) is not None]
                    if saved:
                        data = response.model_dump() | {"memory_candidates": saved}
                        if (academic and academic.action == "MEMORY_CANDIDATE" and intent.source == "qwen"
                                and not deltas and len(saved) == 1 and saved[0].category == "long_term"):
                            action = BusinessAction(action="CONFIRM_MEMORY", target_id=saved[0].memory_id,
                                                    curriculum=context.curriculum)
                            pending = self.lifecycle.propose(action, current, key_id)
                            projected = intent.model_dump() | {
                                "intent_type": "CONFIRM_MEMORY", "business_action": action,
                                "read_only": False, "requires_confirmation": True,
                            }
                            note = "长期偏好待确认。请在「我的记忆」中核对后授权。"
                            data.update(intent=projected, message=(academic.message + "\n\n" if academic.message else "") + note)
                            history[-1]["text"] = note
                        log.info("memory_candidate request=%s persisted=%d authorization=%s projection=%s",
                                 context.request_id, len(saved), bool(pending and pending.get("token")),
                                 data["intent"]["intent_type"])
                        response = ChatTurnResponse.model_validate(data)
            if (response.planning is not None and candidates_enabled(self.db)
                    and not (academic and (response.planning.is_simulated or academic.action))):
                store_candidates(self.db, context, key_id, response.planning, context.state_version + bool(deltas))
                draft = create_draft_plan(self.db, context, key_id, response.planning)
                if draft is not None:
                    response = ChatTurnResponse.model_validate(response.model_dump() | {
                        "planning": response.planning.model_dump() | {"plan_version": draft},
                    })
            if response.source == "qwen" and response.planning and not (academic and academic.action):
                try:
                    explanation = explain_planning(response.planning, audit=response.audit)
                except (AIError, ValueError) as exc:
                    log.warning("plan_explanation_unavailable request=%s reason=%s",
                                context.request_id, getattr(exc, "code", type(exc).__name__))
                else:
                    text = response.message
                    # Keep RC4 wire fields stable while giving the presentation an explicit boundary.
                    split = min((index for heading in ("相关课程", "规划课程", "工具调用", "官方来源")
                                 if (index := text.find(f"\n\n{heading}\n")) >= 0), default=len(text))
                    response = response.model_copy(update={
                        "message": text[:split] + "\n\n### 规划求解说明\n" + explanation.text + "\n<!-- /planning-details -->" + text[split:],
                    })
            if self.save_board and (response.audit or response.planning) and not (
                response.planning and response.planning.scenario_diff
            ) and not (academic and academic.action):
                self.save_board(self.db, key_id, response, context.state_version + bool(deltas), revision + 1)
            if academic and getattr(academic,"memory_update",None) and response.status=="ok" and not academic.action:
                from .academic_memory import apply
                from .turn_stream import turn_cards
                m = academic.memory_update
                apply(self.db,trusted_student_id,key_id,m["revision"],m["changes"],context.request_id)
                if turn_cards.get() is not None:
                    turn_cards.get()["memoryChanges"] = list(m["changes"])
            if academic and getattr(academic, "scenario_snapshot", None) is not None and response.status == "ok" and not academic.action:
                updated = dict(updated)
                if academic.scenario_snapshot:
                    updated["advice.scenario"] = academic.scenario_snapshot
                else:
                    updated.pop("advice.scenario", None)
            if academic and getattr(academic, "skill_snapshot", None) is not None and response.status == "ok" and not academic.action:
                updated = dict(updated)
                if academic.skill_snapshot:
                    updated["advice.skills"] = academic.skill_snapshot
                else:
                    updated.pop("advice.skills", None)
            if academic and getattr(academic, "advice_snapshot", None) is not None and response.status == "ok" and not academic.action:
                updated = dict(updated)
                if academic.advice_snapshot:
                    updated["advice.last_recommendation"] = academic.advice_snapshot
                else:
                    updated.pop("advice.last_recommendation", None)
            # The bounded "most recently discussed object" is bound to the same
            # student/session/version/curriculum as the recommendation snapshot.
            if academic and getattr(academic, "focus_snapshot", None) is not None and response.status == "ok" and not academic.action:
                updated = dict(updated)
                updated["advice.focus"] = academic.focus_snapshot
            if academic and academic.session_bounds is not None and response.status == "ok" and not academic.action:
                updated = dict(updated)
                if academic.session_bounds:
                    updated["advice.session_bounds"] = academic.session_bounds
                else:
                    updated.pop("advice.session_bounds", None)
            # Self-reported facts accumulate independently of business actions: a
            # preference-proposal turn has an action but still states durable facts.
            if academic and getattr(academic, "self_report", None) is not None and response.status == "ok":
                updated = dict(updated)
                if academic.self_report:
                    updated["advice.self_report"] = academic.self_report
                else:
                    updated.pop("advice.self_report", None)
            self.conversations.save(trusted_student_id, session_id, key_id, revision, updated, history,
                                    prior_pending if read_only_agent else pending, display_response=response)
        return response

    @staticmethod
    def _memory_response(context, note):
        return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                                status="ok", curriculum=context.curriculum, student_id=context.student_id,
                                session_id=context.session_id, message=note)
