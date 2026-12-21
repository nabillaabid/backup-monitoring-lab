-- =============================================================================
-- PostgreSQL Schema — Backup Audit History
-- =============================================================================

CREATE TABLE IF NOT EXISTS backup_jobs (
    id              SERIAL PRIMARY KEY,
    job_name        VARCHAR(255) NOT NULL,
    job_type        VARCHAR(50),          -- full, incremental, differential
    source          VARCHAR(50),          -- veeam, datadomain
    status          VARCHAR(20) NOT NULL, -- success, warning, failed
    start_time      TIMESTAMP NOT NULL,
    end_time        TIMESTAMP,
    duration_sec    INTEGER,
    data_size_bytes BIGINT,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS storage_snapshots (
    id              SERIAL PRIMARY KEY,
    source          VARCHAR(50) NOT NULL, -- veeam_repo, datadomain
    total_bytes     BIGINT,
    used_bytes      BIGINT,
    free_bytes      BIGINT,
    dedup_ratio     NUMERIC(6,2),
    compression_ratio NUMERIC(6,2),
    recorded_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS reports (
    id              SERIAL PRIMARY KEY,
    report_type     VARCHAR(20) NOT NULL, -- weekly, monthly
    period_start    DATE NOT NULL,
    period_end      DATE NOT NULL,
    file_path       VARCHAR(512),
    generated_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Index for common queries
CREATE INDEX IF NOT EXISTS idx_backup_jobs_start ON backup_jobs(start_time);
CREATE INDEX IF NOT EXISTS idx_backup_jobs_status ON backup_jobs(status);
CREATE INDEX IF NOT EXISTS idx_storage_snapshots_recorded ON storage_snapshots(recorded_at);
