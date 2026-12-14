"""Repositories for the explicit D02 demo schema."""

import json

from .import_validation import Prerequisite
from ..contracts.v3 import CompletedCourseRecord, PlanVersion
from .connection import ConflictError, PersistenceError, ScopeError


class _Repository:
    def __init__(self, connection):
        self.db = connection

    def _write(self, sql, params):
        if not self.db.in_transaction:
            raise PersistenceError("Repository writes require an explicit transaction")
        return self.db.execute(sql, params)

    def _one(self, sql, params):
        return self.db.execute(sql, params).fetchone()


class CurriculumRepository(_Repository):
    def catalog(self, cohort, curriculum_id=None):
        return self.db.execute(
            "SELECT * FROM curricula WHERE cohort = ? OR curriculum_id = ? ORDER BY id",
            (cohort, curriculum_id),
        ).fetchall()

    def register_demo_track(self, major_code, program_track):
        self._write("INSERT INTO demo_tracks VALUES (?, ?) ON CONFLICT DO NOTHING",
                    (major_code, program_track))

    def add(self, key):
        return self._write("""INSERT INTO curricula
            (cohort, major_code, program_track, curriculum_id, curriculum_version)
            VALUES (:cohort, :major_code, :program_track, :curriculum_id, :curriculum_version)""",
                           key.model_dump()).lastrowid

    def find(self, key):
        return self._one("""SELECT * FROM curricula WHERE cohort = :cohort
            AND major_code = :major_code AND program_track = :program_track
            AND curriculum_id = :curriculum_id AND curriculum_version = :curriculum_version""",
                         key.model_dump())

    def _require(self, key):
        row = self.find(key)
        if row is None:
            raise ScopeError("Unknown curriculum version")
        return row["id"]

    def add_rule(self, key, rule_id, description):
        self._write("INSERT INTO curriculum_rules VALUES (?, ?, ?)",
                    (self._require(key), rule_id, description))

    def rules(self, key):
        return self.db.execute("""SELECT * FROM curriculum_rules WHERE curriculum_fk = ?
            ORDER BY rule_id""", (self._require(key),)).fetchall()


class StudentRepository(_Repository):
    def add(self, profile):
        curriculum_fk = (CurriculumRepository(self.db)._require(profile.curriculum)
                         if profile.curriculum is not None else None)
        self._write("""INSERT INTO students
            (student_id, cohort, major_code, program_track, curriculum_fk)
            VALUES (?, ?, ?, ?, ?)""",
                    (profile.student_id, profile.cohort, profile.major_code,
                     profile.program_track, curriculum_fk))

    def get(self, student_id):
        return self._one("SELECT * FROM students WHERE student_id = ?", (student_id,))

    def bind(self, student_id, key, expected_version):
        key_id = CurriculumRepository(self.db)._require(key)
        changed = self._write("""UPDATE students SET curriculum_fk = ?, major_code = ?,
            program_track = ?, state_version = state_version + 1, updated_at = CURRENT_TIMESTAMP
            WHERE student_id = ? AND cohort = ? AND state_version = ?""",
                              (key_id, key.major_code, key.program_track, student_id,
                               key.cohort, expected_version))
        if changed.rowcount != 1:
            raise ConflictError("Student, cohort or expected version does not match")


class SessionRepository(_Repository):
    def add(self, student_id, session_id):
        changed = self._write("""INSERT INTO chat_sessions (student_id, session_id, curriculum_fk)
            SELECT student_id, ?, curriculum_fk FROM students WHERE student_id = ?""",
                              (session_id, student_id))
        if changed.rowcount != 1:
            raise ScopeError("Unknown student")

    def get(self, student_id, session_id):
        return self._one("""SELECT * FROM chat_sessions WHERE student_id = ? AND session_id = ?""",
                         (student_id, session_id))

    def _require(self, student_id, session_id):
        row = self.get(student_id, session_id)
        if row is None:
            raise ScopeError("Session unavailable for this student")
        return row["curriculum_fk"]


class CourseRecordRepository(_Repository):
    def declared_grades(self, student_id, key):
        if not any(row["name"] == "grade" for row in self.db.execute("PRAGMA table_info(personal_course_records)")):
            return {}
        key_id = CurriculumRepository(self.db)._require(key)
        return {row["course_code"]: row["grade"] for row in self.db.execute("""
            SELECT course_code,grade FROM personal_course_records p
            WHERE student_id=? AND curriculum_fk=? AND grade IS NOT NULL
              AND NOT EXISTS (SELECT 1 FROM course_records r WHERE r.student_id=p.student_id
              AND r.curriculum_fk=p.curriculum_fk AND r.course_code=p.course_code AND r.simulated=0)
            """, (student_id, key_id))}


    def add(self, student_id, session_id, course_code, *, completion_status, source, simulated,
            confirmed=False, source_ref=None):
        key_id = SessionRepository(self.db)._require(student_id, session_id)
        if key_id is None:
            raise ScopeError("Session has no curriculum version")
        self._write("""INSERT INTO course_records
            (student_id, session_id, curriculum_fk, course_code, source, simulated,
             completion_status, confirmed, source_ref)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (student_id, session_id, key_id, course_code, source, simulated,
                     completion_status, confirmed, source_ref))

    def list(self, student_id, key):
        key_id = CurriculumRepository(self.db)._require(key)
        return self.db.execute("""SELECT * FROM course_records
            WHERE student_id = ? AND curriculum_fk = ? ORDER BY course_code""",
                               (student_id, key_id)).fetchall()


    def review_records(self, student_id, key, *, personal=False):
        records = self.completed(student_id, key)
        official = {r.course_code:r for r in records if r.source_type == "VERIFIED"}
        rows = {r.course_code:r for r in records if personal and r.source_type == "USER_DECLARED"}
        for code, row in official.items():
            rows.pop(code, None)
            if row.confirmed:
                rows[code] = row
        return list(rows.values())

    def completed(self, student_id, key, *, include_simulated=False):
        records = []
        for row in self.list(student_id, key):
            if row["completion_status"] is None or (row["simulated"] and not include_simulated):
                continue
            source_type = ("SIMULATED" if row["simulated"] else
                           {"verified": "VERIFIED", "user": "USER_DECLARED"}[row["source"]])
            records.append(CompletedCourseRecord(
                student_id=student_id, curriculum=key, course_code=row["course_code"],
                completion_status=row["completion_status"], source_type=source_type,
                confirmed=bool(row["confirmed"]), source_ref=row["source_ref"],
            ))
        if self._one("SELECT 1 FROM sqlite_master WHERE name='personal_course_records'", ()) is not None:
            key_id = CurriculumRepository(self.db)._require(key)
            occupied = {record.course_code for record in records if record.source_type != "SIMULATED"}
            for row in self.db.execute("""SELECT course_code,status FROM personal_course_records
                WHERE student_id=? AND curriculum_fk=? ORDER BY course_code""", (student_id, key_id)):
                if row["course_code"] not in occupied:
                    records.append(CompletedCourseRecord(
                        student_id=student_id, curriculum=key, course_code=row["course_code"],
                        completion_status=row["status"], source_type="USER_DECLARED", confirmed=False,
                    ))
        return records


class MemoryRepository(_Repository):
    def action_targets(self, student_id, session_id, *, status, memory_id=None):
        return self.db.execute(
            """SELECT m.memory_id, m.content, m.source, m.status
               FROM student_memory m JOIN chat_sessions s ON s.student_id=m.student_id
               WHERE s.student_id=? AND s.session_id=?
               AND (m.curriculum_fk IS NULL OR m.curriculum_fk=s.curriculum_fk)
               AND m.simulated=0 AND m.category='long_term'
               AND m.source IN ('user','qwen') AND m.status=?
               AND (? IS NULL OR m.memory_id=?) LIMIT 2""",
            (student_id, session_id, status, memory_id, memory_id),
        ).fetchall()

    def confirmed_for_scope(self, student_id, key):
        key_id = CurriculumRepository(self.db)._require(key) if key is not None else None
        return self.db.execute("""SELECT * FROM student_memory
            WHERE student_id = ? AND status = 'confirmed' AND simulated = 0
            AND (curriculum_fk IS NULL OR curriculum_fk = ?) ORDER BY memory_id""",
                               (student_id, key_id)).fetchall()

    def add(self, student_id, session_id, memory, *, simulated):
        session_key = SessionRepository(self.db)._require(student_id, session_id)
        key_id = (CurriculumRepository(self.db)._require(memory.curriculum)
                  if memory.curriculum is not None else None)
        if memory.student_id != student_id or (key_id is not None and key_id != session_key):
            raise ScopeError("Memory is outside student or curriculum scope")
        self._write("""INSERT INTO student_memory
            (student_id, memory_id, curriculum_fk, category, status, source, content, created_at, simulated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (student_id, memory.memory_id, key_id, memory.category, memory.status,
                     memory.source, memory.content, memory.created_at.isoformat(), simulated))

    def get(self, student_id, memory_id, *, key=None):
        key_id = CurriculumRepository(self.db)._require(key) if key is not None else None
        return self._one("""SELECT * FROM student_memory
            WHERE student_id = ? AND memory_id = ? AND curriculum_fk IS ?""",
                         (student_id, memory_id, key_id))


class PlanRepository(_Repository):
    def add(self, student_id, session_id, plan, *, simulated):
        session_key = SessionRepository(self.db)._require(student_id, session_id)
        key_id = CurriculumRepository(self.db)._require(plan.curriculum)
        if plan.student_id != student_id or key_id != session_key:
            raise ScopeError("Plan is outside student or curriculum scope")
        self._write("""INSERT INTO plan_versions
            (student_id, session_id, curriculum_fk, plan_id, version, status, created_at, simulated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (student_id, session_id, key_id, plan.plan_id, plan.version, plan.status,
                     plan.created_at.isoformat(), simulated))

    def references(self, student_id, session_id, key):
        key_id = CurriculumRepository(self.db)._require(key)
        current = self._one("""SELECT plan_id, version, status, created_at FROM plan_versions
            WHERE student_id = ? AND (session_id = ? OR status = 'confirmed') AND curriculum_fk = ?
            AND simulated = 0 AND status IN ('draft', 'confirmed')
            ORDER BY created_at DESC, version DESC, plan_id LIMIT 1""", (student_id, session_id, key_id))
        if current is None:
            return None, None
        previous = self._one("""SELECT plan_id, version, status, created_at FROM plan_versions
            WHERE student_id = ? AND curriculum_fk = ? AND plan_id = ? AND version < ?
            AND simulated = 0 AND status = 'superseded' ORDER BY version DESC LIMIT 1""",
                             (student_id, key_id, current["plan_id"], current["version"]))
        return tuple(PlanVersion(student_id=student_id, curriculum=key, **dict(row))
                     if row is not None else None for row in (current, previous))

    def history(self, student_id, key, plan_id, *, version=None):
        key_id = CurriculumRepository(self.db)._require(key)
        return self.db.execute("""SELECT plan_id, version, status, created_at FROM plan_versions
            WHERE student_id=? AND curriculum_fk=? AND plan_id=? AND simulated=0
            AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 20""",
            (student_id, key_id, plan_id, version, version)).fetchall()

    def get(self, student_id, key, plan_id, version):
        key_id = CurriculumRepository(self.db)._require(key)
        return self._one("""SELECT * FROM plan_versions
            WHERE student_id = ? AND curriculum_fk = ? AND plan_id = ? AND version = ?""",
                         (student_id, key_id, plan_id, version))


class StagedCurriculumRepository(_Repository):
    def payload(self, key, *, kind="official"):
        if self._one(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='curriculum_import_stage'", (),
        ) is None:
            return None
        from .importer import _canonical

        row = self._one(
            "SELECT payload FROM curriculum_import_stage WHERE kind=? AND curriculum_key=?",
            (kind, _canonical(key.model_dump(mode="json"))),
        )
        return json.loads(row[0])["curriculum"] if row is not None else None

    def prerequisites(self, key, *, kind="official"):
        data = self.payload(key, kind=kind)
        if data is None:
            return []
        rules = [Prerequisite.model_validate(rule)
                 for rule in data.get("prerequisites", [])]
        if any(rule.curriculum != key for rule in rules):
            raise ScopeError("Staged prerequisite has another curriculum")
        return rules
