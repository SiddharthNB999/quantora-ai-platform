# API & Provider Configuration Guide

All private credentials MUST be placed in backend `.env` (or server secret manager). Never put private API keys in `NEXT_PUBLIC_*` frontend variables or commit `.env` to Git.

## Public Key-Free Providers (Ready immediately)
| Provider | Env Flag | Notes |
| --- | --- | --- |
| World Bank Open Data | `WORLDBANK_ENABLED=true` | Free CC-BY REST API for global GDP/macro. |
| IMF DataMapper | `IMF_ENABLED=true` | Free public REST API for CPI/macro series. |
| GDELT Project 2.0 | `GDELT_ENABLED=true` | Free global news/event discovery API. |
| Kaggle Importer | N/A | Manual CSV/JSON/Parquet upload in Data Centre. |

## Free-Tier API Key Providers
| Provider | Env Vars | Official Signup / Docs | Important Limitation |
| --- | --- | --- | --- |
| Gemini AI | `GEMINI_API_KEY`, `GEMINI_MODEL_ID=gemini-3.5-flash` | ai.google.dev | Never silently substitutes another model. |
| ICICI Direct Breeze | `BREEZE_API_KEY`, `BREEZE_API_SECRET`, `BREEZE_SESSION_TOKEN` | api.icicidirect.com/breezeapi/documents/index.html | Eligible ICICI account; NSE only (not BSE); daily session token. |
| Alpaca Market Data | `ALPACA_API_KEY`, `ALPACA_API_SECRET`, `ALPACA_DATA_FEED=iex` | docs.alpaca.markets | Free Basic plan is IEX only, NOT full SIP. |
| Twelve Data | `TWELVEDATA_API_KEY` | twelvedata.com/docs | Credit-tracked free plan; no continuous WS assumed. |
| Alpha Vantage | `ALPHAVANTAGE_API_KEY` | alphavantage.co/documentation | Strict 25 requests/day cap on free plan. |
| FRED & ALFRED | `FRED_API_KEY` | fred.stlouisfed.org/docs/api/fred | Free key; ALFRED enables point-in-time vintages. |
| SEC EDGAR | `SEC_USER_AGENT="QuantoraAI email@domain.com"` | sec.gov/edgar/sec-api-documentation | Fair access max 10 req/sec. |
| US BEA / BLS / data.gov.in / MoSPI | `BEA_API_KEY`, `BLS_API_KEY`, `DATAGOVIN_API_KEY`, `MOSPI_API_KEY` | Official portals | Free registrations. |

## Disabled / Restricted by Policy
- **NSE India / BSE India:** Automated scraping of websites is disabled; use authorized APIs or EOD imports.
- **TrueData:** Disabled (`TRUEDATA_ENABLED=false`) until commercial API license is confirmed.
- **Yahoo Finance:** Manual reference only; disabled for production pipelines.
