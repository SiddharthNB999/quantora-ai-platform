# Deployment Guide (Zero-Cost Initial Architecture)

## Recommended Separation
Keep frontend hosting, backend API/workers, and PostgreSQL database decoupled:
- **Database:** Supabase Free Tier (PostgreSQL + Auth + RLS). Run `supabase/migrations/001–003.sql`.
- **Frontend:** Vercel Hobby / Netlify (Next.js 15). Set `BACKEND_INTERNAL_URL` to your deployed FastAPI origin.
- **Backend + Worker:** Render / Railway / Fly.io / Oracle Always-Free VM. Note: free web dynos that sleep will interrupt continuous WebSocket feeds and 5-minute archival sweeps — use a persistent process for continuous collection.

## Pre-Production Checklist
1. Generate a strong random `JWT_SECRET_KEY` and `CREDENTIAL_ENCRYPTION_KEY`.
2. Set `DATABASE_URL` to your Supabase PostgreSQL connection string (`postgresql+psycopg://...`).
3. Set `CORS_ORIGINS` strictly to your production frontend domain.
4. Keep `GEMINI_API_KEY` and all broker/market keys exclusively in backend secret storage.
5. Verify provider licensing before exposing any data feed to external/commercial users.
6. Run `pytest` and verify `npm run build` pass cleanly before deploying.
