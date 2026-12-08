from ..contracts.v3 import ChatContext, Memory
from ..db.connection import ScopeError
from ..db.repository import CurriculumRepository, MemoryRepository, SessionRepository, StudentRepository
from .classifier import Classification
from .scope import is_effective
from .preferences import preference


class MemoryService:
    def __init__(self, connection):
        self.db = connection
        self.curricula = CurriculumRepository(connection)
        self.students = StudentRepository(connection)
        self.sessions = SessionRepository(connection)
        self.memories = MemoryRepository(connection)

    def _scope(self, context):
        if context.profile is None or context.session_id is None or context.curriculum is None:
            raise ScopeError("Memory requires a bound student and session")
        student_id = context.profile.student_id
        student = self.students.get(student_id)
        session = self.sessions.get(student_id, context.session_id)
        curriculum = self.curricula.find(context.curriculum)
        if (student is None or session is None or curriculum is None
                or student["curriculum_fk"] != curriculum["id"]
                or session["curriculum_fk"] != curriculum["id"]):
            raise ScopeError("Memory context is outside student, session or current curriculum")
        return student_id, bool(curriculum["simulated"])

    def persist_candidates(self, context: ChatContext, result: Classification) -> int:
        student_id, simulated = self._scope(context)
        if result.status != "CLASSIFIED":
            return 0
        official_catalog = self.db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='official_catalog_bindings'"
        ).fetchone() and self.db.execute(
            """SELECT 1 FROM official_catalog_bindings b JOIN students s
               ON s.curriculum_fk=b.curriculum_fk WHERE s.student_id=?""", (student_id,)
        ).fetchone()
        persisted = 0
        for item in result.candidates:
            memory = item.memory
            if (item.session_id != context.session_id
                    or memory.student_id != student_id or memory.status != "pending"):
                raise ScopeError("Invalid candidate scope or lifecycle status")
            if memory.category in ("long_term", "fact"):
                scoped_simulated = simulated and not (official_catalog and memory.category == "long_term")
                normalized = preference(memory.content) if memory.category == "long_term" else None
                if normalized is not None and self.db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='memory_action_receipts'"
                ).fetchone():
                    key_id = self.curricula.find(memory.curriculum)["id"] if memory.curriculum else None
                    rows = self.db.execute(
                        """SELECT content FROM student_memory WHERE student_id=? AND curriculum_fk IS ?
                           AND category='long_term' AND simulated=? AND status IN ('pending','confirmed')""",
                        (student_id, key_id, scoped_simulated or item.simulated),
                    )
                    if any(preference(row["content"]) == normalized for row in rows):
                        continue
                self.memories.add(student_id, context.session_id, memory,
                                  simulated=scoped_simulated or item.simulated)
                persisted += 1
        return persisted

    def effective_preferences(self, context: ChatContext) -> tuple[Memory, ...]:
        student_id, _ = self._scope(context)
        effective = []
        for row in self.memories.confirmed_for_scope(student_id, context.curriculum):
            fields = {name: row[name] for name in Memory.model_fields if name != "curriculum"}
            fields["curriculum"] = context.curriculum if row["curriculum_fk"] is not None else None
            memory = Memory.model_validate(fields)
            if is_effective(memory, context, simulated=bool(row["simulated"])):
                effective.append(memory)
        return tuple(effective)
