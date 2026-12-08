CREATE TABLE official_catalog_evidence (
    curriculum_fk INTEGER PRIMARY KEY REFERENCES official_catalog_bindings(curriculum_fk),
    payload_sha256 TEXT NOT NULL CHECK (length(payload_sha256) = 64)
);
