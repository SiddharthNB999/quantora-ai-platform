# Security Architecture

- **Password Storage:** PBKDF2-HMAC-SHA256 (210,000 iterations) with per-user 16-byte random salt and constant-time comparison (`hmac.compare_digest`).
- **Authentication:** Supports both **Supabase Auth JWT** (`SUPABASE_JWT_SECRET`) and locally signed HS256 JWTs.
- **Row Level Security:** Supabase migration `002_rls_policies.sql` isolates profiles, watchlists, chat history, and audit logs strictly to `auth.uid()`.
- **Secret Isolation:** Private API keys, service-role keys, and database credentials stay strictly server-side; `/api/setup/status` exposes booleans ONLY. Optional encrypted config notes use Fernet symmetric encryption.
- **Transport & Headers:** CORS allowlist, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`.
- **Rate Limiting:** Sliding-window per-IP API rate limiter (`API_RATE_LIMIT_PER_MINUTE=120`).
- **Audit Logging:** Registration, login, and sensitive mutations logged to `audit_logs`.
- **No Scraping Bypass:** Unauthorized exchange/website scraping and license bypasses are intentionally disabled.
