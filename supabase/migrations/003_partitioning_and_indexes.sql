-- ==============================================================================
-- QUANTORA AI — Migration 003: Time-Series Indexing & Partitioning Guidance
-- ==============================================================================
-- Helper BRIN indexes for high-volume append-only historical tables and
-- a stored function for archival safety verification before rolling-cache pruning.
-- ==============================================================================

CREATE INDEX IF NOT EXISTS brin_raw_archive_observed_at
    ON market_raw_archive USING BRIN (observed_at);

CREATE INDEX IF NOT EXISTS brin_hist_1m_interval_start
    ON historical_market_1m USING BRIN (interval_start);

CREATE INDEX IF NOT EXISTS brin_hist_5m_interval_start
    ON historical_market_5m USING BRIN (interval_start);

CREATE INDEX IF NOT EXISTS brin_api_usage_created_at
    ON api_usage_logs USING BRIN (created_at);

-- Transaction-safe rolling cache prune guard:
-- Deletes ONLY records that are explicitly flagged archived=TRUE AND verified
-- to exist in market_raw_archive AND older than the configured retention cutoff.
CREATE OR REPLACE FUNCTION prune_archived_live_ticks(retention_seconds INTEGER DEFAULT 300)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
DECLARE
    deleted_count INTEGER := 0;
BEGIN
    DELETE FROM live_market_ticks l
    WHERE l.archived = TRUE
      AND l.observed_at < (NOW() - make_interval(secs => retention_seconds))
      AND EXISTS (
          SELECT 1 FROM market_raw_archive a
          WHERE a.dedup_key = l.dedup_key
      );
    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END;
$$;
