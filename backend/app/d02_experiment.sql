BEGIN;

CREATE TABLE IF NOT EXISTS curricula (
    id INTEGER PRIMARY KEY,
    cohort INTEGER NOT NULL CHECK (cohort IN (2024, 2025)),
    major_code TEXT NOT NULL CHECK (length(trim(major_code)) > 0),
    program_track TEXT NOT NULL CHECK (length(trim(program_track)) > 0),
    curriculum_id TEXT NOT NULL CHECK (length(trim(curriculum_id)) > 0),
    curriculum_version TEXT NOT NULL CHECK (length(trim(curriculum_version)) > 0),
    simulated INTEGER NOT NULL CHECK (simulated = 1),
    UNIQUE (cohort, major_code, program_track, curriculum_id, curriculum_version)
);
CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY NOT NULL,
    curriculum_fk INTEGER REFERENCES curricula(id)
);
CREATE TABLE IF NOT EXISTS chat_sessions (
    session_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES students(student_id),
    curriculum_fk INTEGER REFERENCES curricula(id)
);
CREATE TABLE IF NOT EXISTS course_records (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    course_code TEXT NOT NULL CHECK (length(trim(course_code)) > 0),
    source TEXT NOT NULL DEFAULT 'simulated' CHECK (source = 'simulated'),
    PRIMARY KEY (student_id, curriculum_fk, course_code)
);
CREATE TABLE IF NOT EXISTS curriculum_rules (
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    rule_id TEXT NOT NULL,
    PRIMARY KEY (curriculum_fk, rule_id)
);
CREATE TABLE IF NOT EXISTS student_memory (
    memory_id TEXT PRIMARY KEY NOT NULL,
    student_id TEXT NOT NULL REFERENCES students(student_id),
    curriculum_fk INTEGER REFERENCES curricula(id),
    status TEXT NOT NULL CHECK (status IN ('pending', 'deleted'))
);
CREATE TABLE IF NOT EXISTS plan_versions (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    plan_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    status TEXT NOT NULL CHECK (status IN ('draft', 'simulation')),
    PRIMARY KEY (student_id, plan_id, version)
);

COMMIT;
