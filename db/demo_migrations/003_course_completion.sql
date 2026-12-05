ALTER TABLE course_records ADD COLUMN completion_status TEXT;
ALTER TABLE course_records ADD COLUMN confirmed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE course_records ADD COLUMN source_ref TEXT;

CREATE TRIGGER course_records_status_insert
BEFORE INSERT ON course_records
WHEN NEW.completion_status IS NULL
  OR NEW.completion_status NOT IN ('PASSED', 'FAILED', 'IN_PROGRESS')
  OR NEW.confirmed NOT IN (0, 1)
  OR (NEW.source = 'verified' AND (NEW.confirmed <> 1 OR length(trim(coalesce(NEW.source_ref, ''))) = 0))
BEGIN
    SELECT RAISE(ABORT, 'Explicit course status and valid source evidence required');
END;

CREATE TRIGGER course_records_status_update
BEFORE UPDATE OF completion_status, source, simulated, confirmed, source_ref ON course_records
WHEN NEW.completion_status IS NULL
  OR NEW.completion_status NOT IN ('PASSED', 'FAILED', 'IN_PROGRESS')
  OR NEW.confirmed NOT IN (0, 1)
  OR (NEW.source = 'verified' AND (NEW.confirmed <> 1 OR length(trim(coalesce(NEW.source_ref, ''))) = 0))
BEGIN
    SELECT RAISE(ABORT, 'Explicit course status and valid source evidence required');
END;
