PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS fixtures (
    id TEXT PRIMARY KEY,
    competition TEXT NOT NULL,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    kickoff_utc TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    retrieved_at_utc TEXT NOT NULL,
    verification_status TEXT NOT NULL CHECK (verification_status IN ('verified', 'unverified')),
    CHECK (home_team <> away_team)
);

-- Manual verification evidence is separate from original provider provenance.
CREATE TABLE IF NOT EXISTS fixture_verifications (
    verification_id TEXT PRIMARY KEY,
    fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    verified_at_utc TEXT NOT NULL,
    method TEXT NOT NULL CHECK (method IN ('manual')),
    notes TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS fixture_verifications_fixture_time
ON fixture_verifications(fixture_id, verified_at_utc);

CREATE TRIGGER IF NOT EXISTS fixture_verifications_no_replace
BEFORE INSERT ON fixture_verifications
WHEN EXISTS (SELECT 1 FROM fixture_verifications WHERE verification_id = NEW.verification_id)
BEGIN
    SELECT RAISE(ABORT, 'fixture verification evidence is immutable');
END;

CREATE TRIGGER IF NOT EXISTS fixture_verifications_no_update
BEFORE UPDATE ON fixture_verifications
BEGIN
    SELECT RAISE(ABORT, 'fixture verification evidence is immutable');
END;

CREATE TRIGGER IF NOT EXISTS fixture_verifications_no_delete
BEFORE DELETE ON fixture_verifications
BEGIN
    SELECT RAISE(ABORT, 'fixture verification evidence is immutable');
END;

CREATE TRIGGER IF NOT EXISTS fixtures_verified_requires_evidence
BEFORE UPDATE OF verification_status ON fixtures
WHEN NEW.verification_status = 'verified'
 AND OLD.verification_status <> 'verified'
 AND NOT EXISTS (
     SELECT 1 FROM fixture_verifications WHERE fixture_id = OLD.id
 )
BEGIN
    SELECT RAISE(ABORT, 'verification evidence is required');
END;

CREATE TABLE IF NOT EXISTS provider_fixture_metadata (
    fixture_id TEXT PRIMARY KEY REFERENCES fixtures(id),
    league_id INTEGER NOT NULL,
    season INTEGER NOT NULL,
    home_team_id INTEGER NOT NULL,
    away_team_id INTEGER NOT NULL
);

-- Provider identifiers are provenance, not editable fixture labels. Keep the
-- mapping immutable so later forecasts cannot silently switch competitions
-- or teams after an import has been reviewed.
CREATE TRIGGER IF NOT EXISTS provider_fixture_metadata_valid_insert
BEFORE INSERT ON provider_fixture_metadata
WHEN NEW.league_id <= 0
  OR NEW.season < 1900 OR NEW.season > 2200
  OR NEW.home_team_id <= 0 OR NEW.away_team_id <= 0
  OR NEW.home_team_id = NEW.away_team_id
BEGIN
    SELECT RAISE(ABORT, 'invalid provider fixture metadata');
END;

CREATE TRIGGER IF NOT EXISTS provider_fixture_metadata_no_replace
BEFORE INSERT ON provider_fixture_metadata
WHEN EXISTS (SELECT 1 FROM provider_fixture_metadata WHERE fixture_id = NEW.fixture_id)
BEGIN
    SELECT RAISE(ABORT, 'provider fixture metadata is immutable');
END;

CREATE TRIGGER IF NOT EXISTS provider_fixture_metadata_no_update
BEFORE UPDATE ON provider_fixture_metadata
BEGIN
    SELECT RAISE(ABORT, 'provider fixture metadata is immutable');
END;

CREATE TRIGGER IF NOT EXISTS provider_fixture_metadata_no_delete
BEFORE DELETE ON provider_fixture_metadata
BEGIN
    SELECT RAISE(ABORT, 'provider fixture metadata is immutable');
END;

CREATE TABLE IF NOT EXISTS data_snapshots (
    id TEXT PRIMARY KEY,
    fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    captured_at_utc TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    content_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS predictions (
    id TEXT PRIMARY KEY,
    fixture_id TEXT NOT NULL REFERENCES fixtures(id),
    snapshot_id TEXT NOT NULL REFERENCES data_snapshots(id),
    created_at_utc TEXT NOT NULL,
    model_version TEXT NOT NULL,
    home_lambda REAL NOT NULL CHECK (home_lambda >= 0),
    away_lambda REAL NOT NULL CHECK (away_lambda >= 0),
    probabilities_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded'))
);

CREATE TABLE IF NOT EXISTS outcomes (
    fixture_id TEXT PRIMARY KEY REFERENCES fixtures(id),
    recorded_at_utc TEXT NOT NULL,
    home_goals INTEGER NOT NULL CHECK (home_goals >= 0),
    away_goals INTEGER NOT NULL CHECK (away_goals >= 0),
    source_name TEXT NOT NULL,
    source_url TEXT NOT NULL
);

CREATE TRIGGER IF NOT EXISTS predictions_no_replace
BEFORE INSERT ON predictions
WHEN EXISTS (SELECT 1 FROM predictions WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'prediction records are immutable');
END;

CREATE TRIGGER IF NOT EXISTS predictions_no_update
BEFORE UPDATE ON predictions
BEGIN
    SELECT RAISE(ABORT, 'prediction records are immutable');
END;

CREATE TRIGGER IF NOT EXISTS predictions_no_delete
BEFORE DELETE ON predictions
BEGIN
    SELECT RAISE(ABORT, 'prediction records are immutable');
END;

CREATE TRIGGER IF NOT EXISTS snapshots_no_replace
BEFORE INSERT ON data_snapshots
WHEN EXISTS (SELECT 1 FROM data_snapshots WHERE id = NEW.id)
BEGIN
    SELECT RAISE(ABORT, 'source snapshots are immutable');
END;

CREATE TRIGGER IF NOT EXISTS snapshots_no_update
BEFORE UPDATE ON data_snapshots
BEGIN
    SELECT RAISE(ABORT, 'source snapshots are immutable');
END;

CREATE TRIGGER IF NOT EXISTS snapshots_no_delete
BEFORE DELETE ON data_snapshots
BEGIN
    SELECT RAISE(ABORT, 'source snapshots are immutable');
END;

-- Recorded final scores are also immutable audit evidence.
CREATE TRIGGER IF NOT EXISTS outcomes_no_replace
BEFORE INSERT ON outcomes
WHEN EXISTS (SELECT 1 FROM outcomes WHERE fixture_id = NEW.fixture_id)
BEGIN
    SELECT RAISE(ABORT, 'outcome records are immutable');
END;

CREATE TRIGGER IF NOT EXISTS outcomes_no_update
BEFORE UPDATE ON outcomes
BEGIN
    SELECT RAISE(ABORT, 'outcome records are immutable');
END;

CREATE TRIGGER IF NOT EXISTS outcomes_no_delete
BEFORE DELETE ON outcomes
BEGIN
    SELECT RAISE(ABORT, 'outcome records are immutable');
END;


-- A fixture with immutable research records cannot be moved back into the
-- unverified queue or have its identity/provenance silently rewritten.
CREATE TRIGGER IF NOT EXISTS fixtures_no_verification_downgrade_after_research
BEFORE UPDATE OF verification_status ON fixtures
WHEN NEW.verification_status = 'unverified'
 AND OLD.verification_status = 'verified'
 AND (
     EXISTS (SELECT 1 FROM predictions WHERE fixture_id = OLD.id)
     OR EXISTS (SELECT 1 FROM outcomes WHERE fixture_id = OLD.id)
 )
BEGIN
    SELECT RAISE(ABORT, 'fixture verification cannot be downgraded after research records exist');
END;

CREATE TRIGGER IF NOT EXISTS fixtures_identity_immutable_after_research
BEFORE UPDATE OF competition, home_team, away_team, kickoff_utc, source_name, source_url, retrieved_at_utc ON fixtures
WHEN EXISTS (SELECT 1 FROM predictions WHERE fixture_id = OLD.id)
  OR EXISTS (SELECT 1 FROM outcomes WHERE fixture_id = OLD.id)
BEGIN
    SELECT RAISE(ABORT, 'fixture identity and provenance are immutable after research records exist');
END;
