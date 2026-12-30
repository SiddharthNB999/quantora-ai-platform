-- ==============================================================================
-- QUANTORA AI — Migration 002: Supabase Row Level Security (RLS) Policies
-- ==============================================================================
-- Strictly protects user-owned data (profiles, watchlists, chat history, audit logs).
-- Blocks anonymous writes to market/archive/registry tables.
-- Backend service_role bypasses RLS for verified server-side ingestion workers.
-- ==============================================================================

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_watchlists ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_watchlist_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_chat_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;

-- Public read-only reference / verified market data tables
ALTER TABLE exchanges ENABLE ROW LEVEL SECURITY;
ALTER TABLE instruments ENABLE ROW LEVEL SECURITY;
ALTER TABLE market_prices ENABLE ROW LEVEL SECURITY;
ALTER TABLE historical_market_daily ENABLE ROW LEVEL SECURITY;
ALTER TABLE economic_indicators ENABLE ROW LEVEL SECURITY;
ALTER TABLE news_articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE data_source_registry ENABLE ROW LEVEL SECURITY;

-- User profile isolation
CREATE POLICY "Users read own profile"
    ON user_profiles FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users update own profile"
    ON user_profiles FOR UPDATE
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

-- Watchlist isolation
CREATE POLICY "Users manage own watchlists"
    ON user_watchlists FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Users manage own watchlist items"
    ON user_watchlist_items FOR ALL
    USING (
        EXISTS (
            SELECT 1 FROM user_watchlists w
            WHERE w.id = user_watchlist_items.watchlist_id
              AND w.user_id = auth.uid()
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM user_watchlists w
            WHERE w.id = user_watchlist_items.watchlist_id
              AND w.user_id = auth.uid()
        )
    );

-- AI chat history isolation
CREATE POLICY "Users read/write own chat history"
    ON user_chat_history FOR ALL
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

-- Audit log isolation (read-only to owner)
CREATE POLICY "Users read own audit logs"
    ON audit_logs FOR SELECT
    USING (auth.uid() = user_id);

-- Reference market data readable by authenticated users (NO anon/client writes)
CREATE POLICY "Authenticated read exchanges" ON exchanges FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read instruments" ON instruments FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read market prices" ON market_prices FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read daily history" ON historical_market_daily FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read economic indicators" ON economic_indicators FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read news" ON news_articles FOR SELECT TO authenticated USING (true);
CREATE POLICY "Authenticated read provider registry" ON data_source_registry FOR SELECT TO authenticated USING (true);
