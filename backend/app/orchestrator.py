"""Trusted-session D04 orchestration over an injected RC4 intent parser."""
from datetime import datetime, timezone
from time import time
from uuid import uuid4

from pydantic import ValidationError

from .chat_context import ChatContextBuilder
from .contracts.v3 import (
    ACTION_TYPES, BusinessAction, ChatTurnResponse, CurriculumSelector, ErrorDetail,
    IntentClarification, IntentResult,
)
from .conversation import ConversationRepository
from .curriculum_resolver import CurriculumResolver
from .db.connection import ConflictError, ScopeError
from .db.repository import SessionRepository
from .db.transactions import transaction
from .memory.classifier import classify_memory
from .memory.service import MemoryService
from .memory.lifecycle import ACTIONS as MEMORY_ACTIONS, MemoryLifecycle
from .plan_candidates import (candidates_enabled, check_confirmation, create_draft_plan,
                              store_candidates)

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
    def __init__(self, db, parse, *, major_aliases=None, planning=None):
        self.db = db
        self.parse = parse
        self.planning = planning
        self.aliases = major_aliases or {}
        self.conversations = ConversationRepository(db)
        self.contexts = ChatContextBuilder(db)
        self.resolver = CurriculumResolver(db)
        self.lifecycle = MemoryLifecycle(db)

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
            if resolution and resolution.curriculum is not None and (
                resolution.simulated and intent.source == "mock" or resolution.coverage == "VERIFIED"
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
        context = self.contexts.build(**identity, request_id=uuid4().hex)
        words = message.strip().split()
        token = words[1] if len(words) == 2 and words[0] == "确认" else None
        if token and self.lifecycle.enabled() and self.lifecycle.receipt(context, token):
            return self._memory_response(context, "该记忆操作已处理。")
        if context.state_version != expected_state_version:
            raise ConflictError("Student state version changed")
        session = SessionRepository(self.db).get(trusted_student_id, session_id)
        key_id = session["curriculum_fk"]
        revision, state, history, pending = self.conversations.get(trusted_student_id, session_id, key_id)
        if revision != context.turn_index:
            raise ConflictError("Conversation revision changed")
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
            note = ("已取消记忆操作。" if pending.get("operation") else "已取消待澄清的培养方案切换。")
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
        parsed = self.parse(message, context)
        native, intent = parsed if isinstance(parsed, tuple) else (None, parsed)
        intent = IntentResult.model_validate(intent)
        if intent.request_id not in (None, context.request_id):
            raise ScopeError("Intent belongs to a different request")
        if self.planning is not None and intent.business_action is not None and intent.business_action.action in {
            "CONFIRM_PLAN", "ROLLBACK_PLAN",
        }:
            if intent.business_action.action == "CONFIRM_PLAN":
                return self._confirm_plan(context, key_id, revision, state, history, message,
                                          intent.business_action)
            return self._rollback_plan(context, key_id, revision, state, history, message,
                                       intent.business_action)
        classification = None
        if native is not None and context.curriculum is not None:
            classification = classify_memory(native, context, datetime.now(timezone.utc))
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
            message_out = ("请确认操作提案。" if intent.business_action else
                           "已更新规划条件。" if deltas else "已记录本轮请求。")
            response = ChatTurnResponse(**common, status="ok", curriculum=context.curriculum,
                student_id=trusted_student_id, session_id=session_id, message=message_out,
                intent=intent, state_delta=deltas)

        if pending and pending.get("operation"):
            response = response.model_copy(update={
                "message": f"请回复「确认 {pending['token']}」授权本次记忆操作。",
            })
        if (self.planning is not None and response.status == "ok"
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

        history_note = ("已生成记忆操作提案。" if pending and pending.get("operation") else response.message)
        history.extend([{"role": "user", "text": message, "turn_index": revision},
                        {"role": "assistant", "text": history_note, "turn_index": revision}])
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
                        response = ChatTurnResponse.model_validate(
                            response.model_dump() | {"memory_candidates": saved}
                        )
            if response.planning is not None and candidates_enabled(self.db):
                store_candidates(self.db, context, key_id, response.planning, context.state_version + bool(deltas))
                draft = create_draft_plan(self.db, context, key_id, response.planning)
                if draft is not None:
                    planning_payload = response.planning.model_copy(update={"plan_version": draft})
                    response = ChatTurnResponse.model_validate(
                        response.model_dump() | {"planning": planning_payload})
            self.conversations.save(trusted_student_id, session_id, key_id, revision, updated, history, pending)
        return response

    def _confirm_plan(self, context, key_id, revision, state, history, message, action):
        """Resolve an authorized CONFIRM_PLAN: draft -> confirmed, older versions superseded.

        Raises PlanIneligible/ScopeError (mapped to 403) when the persisted candidate is
        absent or ineligible; re-validates the target inside the write transaction.
        """
        check_confirmation(self.db, context, key_id, action)
        identity = dict(trusted_student_id=context.student_id, session_id=context.session_id)
        with transaction(self.db, immediate=True):
            target = self.contexts.validate_plan_proposal(
                action, **identity, expected_state_version=context.state_version)
            self.db.execute("""UPDATE plan_versions SET status='confirmed'
                               WHERE student_id=? AND plan_id=? AND version=?
                               AND status='draft' AND simulated=0""",
                            (context.student_id, target.plan_id, target.version))
            self.db.execute("""UPDATE plan_versions SET status='superseded'
                               WHERE student_id=? AND plan_id=? AND version < ?
                               AND status='confirmed' AND simulated=0""",
                            (context.student_id, target.plan_id, target.version))
            note = "规划方案已确认。"
            history.extend([{"role": "user", "text": message, "turn_index": revision},
                            {"role": "assistant", "text": note, "turn_index": revision}])
            self.conversations.save(context.student_id, context.session_id, key_id,
                                    revision, state, history, None)
        return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                                status="ok", curriculum=context.curriculum, student_id=context.student_id,
                                session_id=context.session_id, message=note)

    def _rollback_plan(self, context, key_id, revision, state, history, message, action):
        """Resolve an authorized ROLLBACK_PLAN: restore the previous superseded version.

        The target is the latest superseded version of the current confirmed plan.
        Newer draft/confirmed versions of the same plan are superseded so the restored
        version becomes current again. validate_plan_proposal re-reads the target inside
        the write transaction and raises ScopeError (mapped to 403) when it is absent,
        stale, or outside scope.
        """
        identity = dict(trusted_student_id=context.student_id, session_id=context.session_id)
        with transaction(self.db, immediate=True):
            target = self.contexts.validate_plan_proposal(
                action, **identity, expected_state_version=context.state_version)
            self.db.execute("""UPDATE plan_versions SET status='superseded'
                               WHERE student_id=? AND plan_id=? AND version > ?
                               AND status IN ('draft', 'confirmed') AND simulated=0""",
                            (context.student_id, target.plan_id, target.version))
            self.db.execute("""UPDATE plan_versions SET status='confirmed'
                               WHERE student_id=? AND plan_id=? AND version=?
                               AND status='superseded' AND simulated=0""",
                            (context.student_id, target.plan_id, target.version))
            note = "已回滚到上一版规划方案。"
            history.extend([{"role": "user", "text": message, "turn_index": revision},
                            {"role": "assistant", "text": note, "turn_index": revision}])
            self.conversations.save(context.student_id, context.session_id, key_id,
                                    revision, state, history, None)
        return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                                status="ok", curriculum=context.curriculum, student_id=context.student_id,
                                session_id=context.session_id, message=note)

    @staticmethod
    def _memory_response(context, note):
        return ChatTurnResponse(request_id=context.request_id, source="system", coverage="PENDING",
                                status="ok", curriculum=context.curriculum, student_id=context.student_id,
                                session_id=context.session_id, message=note)
