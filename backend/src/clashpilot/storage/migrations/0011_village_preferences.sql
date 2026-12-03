-- The plan preferences of each village and base (E35, ADR-F2): one replaceable JSON document
-- holding the keys a `POST plans` body lacks. `base` is "home" (the main village) or "builder".
CREATE TABLE village_preferences (
    village_id TEXT NOT NULL REFERENCES villages (village_id) ON DELETE CASCADE,
    base TEXT NOT NULL,
    body_json TEXT NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (village_id, base)
);
