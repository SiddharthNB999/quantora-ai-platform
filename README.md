# QUANTORA AI

**Understand Markets. Analyse Evidence. Forecast Possibilities.**

QUANTORA AI is a production-oriented, mobile-first, full-stack financial intelligence and probabilistic market forecasting platform. It separates **observed** data, **calculated** technical/fundamental metrics, **inferred** sentiment heuristics, and **AI-generated** explanations — with **zero fabricated market prices**.

> **Note:** The workspace repository `SiddharthNB999/SHADOWIQ-ADVANCED` is a separate examination-prep PWA and was preserved completely untouched. QUANTORA AI lives cleanly in `/home/antigravity/quantora-ai`.

---

## Architecture Overview

| Layer | Technology |
| --- | --- |
| **Frontend** | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS, TradingView Lightweight Charts, PWA Manifest |
| **Backend** | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2.0, APScheduler, WebSockets, PyArrow (Parquet) |
| **Database** | Supabase PostgreSQL (`supabase/migrations/001–003.sql`) with Row Level Security; zero-cost local SQLite fallback |
| **Quant & ML** | Pandas, NumPy, SciPy, Scikit-learn, XGBoost, LightGBM (Python — **never** Gemini for numbers) |
| **AI Analyst** | Google Gemini API (configurable `GEMINI_MODEL_ID`, default `gemini-3.5-flash`) with 16 grounded backend tools |
| **Connectors** | 22 independent provider adapters (India, US/Global, Macro, Filings, News, Historical Datasets) |

---

## Beginner Quick Start (Zero Cost)

### 1. Clone / open the project & configure environment
```bash
cp .env.example .env
# Optional: edit .env to add free API keys (FRED, Alpaca Basic, Twelve Data, Gemini, SEC_USER_AGENT).
# Leave blank to start safely with zero fabricated data.
```

### 2. Start the FastAPI Backend
```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
On first startup the backend automatically:
- Creates the database tables and seeds structural reference metadata **only** (exchanges, benchmark symbol definitions with NO fake prices, and 22 data provider entries).
- Runs a **startup recovery sweep** to archive any unarchived completed 5-minute intervals.
- Starts the background 5-minute archival scheduler.

Interactive API docs: `http://localhost:8000/docs`

### 3. Start the Next.js Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`. All `/api/*` requests are proxied server-side to FastAPI so zero private API keys ever reach the browser.

### 4. Populate Real Data Safely (Zero Paid Subscriptions)
Open **Data Centre** (`/data-centre`):
1. Click **Test Connection** on key-free public providers (**World Bank Open Data**, **IMF DataMapper**, **GDELT Project 2.0**) to verify outbound access and store real macro & news records.
2. Upload any legitimate historical OHLCV CSV, JSON, or Parquet file (e.g., from Kaggle or authorized exchange EOD exports) using the **Universal Historical Dataset Importer**. Imported rows are tagged `HISTORICAL_IMPORT`.
3. Add free-tier credentials to `.env` for **ICICI Direct Breeze API** (NSE eligible accounts), **Alpaca Market Data** (free Basic = IEX only), **Twelve Data**, **Alpha Vantage** (25 req/day), **FRED/ALFRED**, and **SEC EDGAR** (`SEC_USER_AGENT`).

---

## Running Automated Tests

```bash
cd backend
.venv/bin/pytest -v
```
Tests run against isolated ephemeral temporary SQLite databases using explicitly synthetic test fixtures — never touching production data.

---

## Documentation Index

- [Architecture](docs/ARCHITECTURE.md)
- [Database Schema & Supabase Migrations](docs/DATABASE.md)
- [API & Provider Configuration](docs/API_CONFIGURATION.md)
- [Deployment Guide](docs/DEPLOYMENT.md)
- [Security Architecture](docs/SECURITY.md)
- [Free-Tier & Licensing Report](docs/LICENSING_AND_FREE_TIER.md)
- [Test Report](docs/TEST_REPORT.md)
- [Truthful Implementation Status Report](docs/IMPLEMENTATION_REPORT.md)
