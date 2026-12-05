CREATE TABLE demo_tracks (
    major_code TEXT NOT NULL CHECK (length(trim(major_code)) > 0),
    program_track TEXT NOT NULL CHECK (length(trim(program_track)) > 0),
    PRIMARY KEY (major_code, program_track)
);

CREATE TABLE demo_seed_runs (name TEXT PRIMARY KEY NOT NULL);

CREATE TABLE curricula (
    id INTEGER PRIMARY KEY,
    cohort INTEGER NOT NULL CHECK (cohort IN (2024, 2025)),
    major_code TEXT NOT NULL,
    program_track TEXT NOT NULL,
    curriculum_id TEXT NOT NULL CHECK (length(trim(curriculum_id)) > 0),
    curriculum_version TEXT NOT NULL CHECK (length(trim(curriculum_version)) > 0),
    simulated INTEGER NOT NULL DEFAULT 1 CHECK (simulated = 1),
    FOREIGN KEY (major_code, program_track) REFERENCES demo_tracks,
    UNIQUE (cohort, major_code, program_track, curriculum_id, curriculum_version),
    UNIQUE (id, cohort, major_code, program_track)
);

CREATE TABLE students (
    student_id TEXT PRIMARY KEY NOT NULL,
    cohort INTEGER NOT NULL CHECK (cohort IN (2024, 2025)),
    major_code TEXT,
    program_track TEXT,
    curriculum_fk INTEGER,
    state_version INTEGER NOT NULL DEFAULT 0 CHECK (state_version >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (curriculum_fk IS NULL OR (major_code IS NOT NULL AND program_track IS NOT NULL)),
    FOREIGN KEY (curriculum_fk, cohort, major_code, program_track)
        REFERENCES curricula(id, cohort, major_code, program_track)
);

CREATE TABLE curriculum_rules (
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    rule_id TEXT NOT NULL,
    description TEXT NOT NULL,
    PRIMARY KEY (curriculum_fk, rule_id)
);

CREATE TABLE chat_sessions (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    session_id TEXT NOT NULL,
    curriculum_fk INTEGER REFERENCES curricula(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (student_id, session_id),
    UNIQUE (student_id, session_id, curriculum_fk)
);

CREATE TABLE course_records (
    student_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    course_code TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('user', 'verified', 'simulated')),
    simulated INTEGER NOT NULL DEFAULT 1 CHECK (simulated = 1),
    CHECK (source <> 'verified' OR simulated = 0),
    CHECK (source <> 'simulated' OR simulated = 1),
    PRIMARY KEY (student_id, curriculum_fk, course_code),
    FOREIGN KEY (student_id, session_id, curriculum_fk)
        REFERENCES chat_sessions(student_id, session_id, curriculum_fk)
);

CREATE TABLE student_memory (
    student_id TEXT NOT NULL REFERENCES students(student_id),
    memory_id TEXT NOT NULL,
    curriculum_fk INTEGER REFERENCES curricula(id),
    category TEXT NOT NULL CHECK (category IN ('long_term', 'current_plan', 'fact', 'simulation')),
    status TEXT NOT NULL CHECK (status IN ('pending', 'confirmed', 'deleted')),
    source TEXT NOT NULL CHECK (source IN ('mock', 'qwen', 'user', 'system')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    simulated INTEGER NOT NULL CHECK (simulated IN (0, 1)),
    CHECK (category NOT IN ('fact', 'current_plan', 'simulation') OR curriculum_fk IS NOT NULL),
    CHECK (status <> 'confirmed' OR (simulated = 0 AND source <> 'mock' AND category <> 'simulation')),
    PRIMARY KEY (student_id, memory_id)
);

CREATE TABLE plan_versions (
    student_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    curriculum_fk INTEGER NOT NULL REFERENCES curricula(id),
    plan_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    status TEXT NOT NULL CHECK (status IN ('draft', 'confirmed', 'superseded', 'simulation')),
    created_at TEXT NOT NULL,
    simulated INTEGER NOT NULL CHECK (simulated IN (0, 1)),
    CHECK (status <> 'simulation' OR simulated = 1),
    CHECK (status <> 'confirmed' OR simulated = 0),
    PRIMARY KEY (student_id, plan_id, version),
    FOREIGN KEY (student_id, session_id, curriculum_fk)
        REFERENCES chat_sessions(student_id, session_id, curriculum_fk)
);
