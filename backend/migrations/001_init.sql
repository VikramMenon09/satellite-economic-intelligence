-- Initial schema. Applied by backend/db.py (schema_version table tracks it).

CREATE TABLE wb_countries (
    iso3      TEXT PRIMARY KEY,
    iso2      TEXT,
    name      TEXT NOT NULL
);

-- One row per HREA STAC item (country-year). Asset href has no token.
CREATE TABLE hrea_items (
    item_id    TEXT PRIMARY KEY,
    iso3       TEXT NOT NULL,
    hrea_name  TEXT NOT NULL,
    year       INTEGER NOT NULL,
    bbox_json  TEXT NOT NULL,
    href       TEXT NOT NULL,
    UNIQUE (iso3, year)
);
CREATE INDEX idx_hrea_items_iso3 ON hrea_items (iso3);

-- Light metrics. region_key = '' means the whole country; otherwise a rounded
-- "w,s,e,n" bbox key for a user-drawn sub-region.
CREATE TABLE light_stats (
    iso3              TEXT NOT NULL,
    region_key        TEXT NOT NULL DEFAULT '',
    region_name       TEXT,
    year              INTEGER NOT NULL,
    mean_light        REAL,
    excess_light      REAL,
    lit_area_km2      REAL,
    valid_pixels      INTEGER,
    background        REAL,
    background_method TEXT,
    lit_threshold     REAL NOT NULL,
    stale             INTEGER NOT NULL DEFAULT 0,
    item_id           TEXT,
    retrieved_at      TEXT NOT NULL,
    PRIMARY KEY (iso3, region_key, year)
);

CREATE TABLE indicators (
    id    TEXT PRIMARY KEY,
    name  TEXT NOT NULL,
    unit  TEXT NOT NULL
);

CREATE TABLE indicator_values (
    indicator_id  TEXT NOT NULL,
    iso3          TEXT NOT NULL,
    year          INTEGER NOT NULL,
    value         REAL NOT NULL,
    retrieved_at  TEXT NOT NULL,
    PRIMARY KEY (indicator_id, iso3, year)
);
CREATE INDEX idx_indicator_values_iso3 ON indicator_values (iso3);

-- Every external fetch. url never contains a SAS token.
CREATE TABLE provenance (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL,
    url         TEXT NOT NULL,
    status      TEXT NOT NULL,
    bytes       INTEGER,
    pixels      INTEGER,
    elapsed_ms  INTEGER,
    detail      TEXT,
    fetched_at  TEXT NOT NULL
);
CREATE INDEX idx_provenance_fetched ON provenance (fetched_at);

CREATE TABLE jobs (
    id           TEXT PRIMARY KEY,
    status       TEXT NOT NULL,
    total        INTEGER NOT NULL,
    done         INTEGER NOT NULL DEFAULT 0,
    failed       INTEGER NOT NULL DEFAULT 0,
    errors_json  TEXT NOT NULL DEFAULT '[]',
    params_json  TEXT NOT NULL DEFAULT '{}',
    started_at   TEXT,
    finished_at  TEXT,
    created_at   TEXT NOT NULL
);

CREATE TABLE settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

CREATE TABLE places_cache (
    q             TEXT PRIMARY KEY,
    result_json   TEXT NOT NULL,
    retrieved_at  TEXT NOT NULL
);
