# Technical Specification: Hybrid Quant-LLM Decision Support System (MVP)

**Status:** Draft  
**Target Market:** Japanese Equities (TOPIX Core30 / Nikkei 225 — 10 liquid large-cap tickers)  
**Primary Objective:** Validate whether LLM-extracted features from unstructured news/IR data improve swing-trade signal quality over a price-only quantitative baseline.

---

## 1. Goals & Non-Goals

### Goals
- Build an automated, reproducible daily pipeline that ingests market data and public news/disclosures.
- Use an LLM strictly for **structured feature extraction** (sentiment, event type, confidence, grounded summary) with strict schema validation.
- Integrate extracted features into **Microsoft Qlib** and evaluate a lightweight ML model (e.g., LightGBM) against a **price-only baseline** including transaction costs and slippage.
- Provide a **Human-in-the-Loop (HITL)** notification layer (e.g., Discord/Slack) that logs user decisions and tracks forward-test performance.

### Non-Goals
- Automated order execution / brokerage API integration (brokerage terms & risk isolation).
- Intraday / high-frequency trading (HFT).
- Fine-tuning foundation LLMs.
- Guaranteeing alpha or outperforming the S&P 500 / TOPIX.

---

## 2. System Architecture

The system enforces a strict boundary between **non-deterministic AI extraction** and **deterministic quantitative evaluation**.

1. **Ingestion Layer (Daily Batch / Docker):** Fetches daily OHLCV stock prices and public news/IR disclosures.
2. **LLM Extraction Layer:** Converts unstructured text into strictly validated structured features.
3. **Quant & Backtest Engine (Microsoft Qlib + LightGBM):** Combines structured features with price/volume indicators and evaluates against a baseline.
4. **Human-in-the-Loop Layer (Discord / CLI):** Sends daily signals with grounded summaries, records user approval/skip decisions, and tracks forward performance.

**Data Flow:**  
`Ingestion Layer` → `LLM Extraction Layer` → `Quant & Backtest Engine` → `Human-in-the-Loop Layer`

---

## 3. Target Universe

10 fixed, high-liquidity Japanese equities stored in an external configuration file (`config/tickers.yaml`) with distinct sector drivers and dense news coverage:

| Sector | Ticker | Company | Primary Driver |
| :--- | :--- | :--- | :--- |
| Auto | `7203.T` | Toyota Motor | FX / EV / Global Auto |
| Electronics & Entertainment | `6758.T` | Sony Group | Earnings / Gaming / Sensors |
| Semiconductor Equipment | `8035.T` | Tokyo Electron | AI / Global Chip Cycle |
| Financials | `8306.T` | Mitsubishi UFJ FG | BOJ Rates / Macro |
| Tech / Telecom | `9984.T` | SoftBank Group | AI / High Volatility |
| Retail | `9983.T` | Fast Retailing | Monthly Sales / Consumer |
| Gaming | `7974.T` | Nintendo | Product Cycles / Earnings |
| Trading House | `8058.T` | Mitsubishi Corp | Commodities / Macro |
| Factory Automation | `6861.T` | Keyence | High-Margin Earnings |
| Healthcare | `4519.T` | Chugai Pharma | Event-Driven / Pipeline |

---

## 4. Data Contracts

To prevent **look-ahead bias**, every record must strictly separate `published_at` (when the market could know) from `ingested_at` (when the pipeline fetched it).

### 4.1 Raw News Item
| Field | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `article_id` | String | Deterministic hash of URL + title for deduplication |
| `ticker` | String | Target ticker symbol (e.g., `7203.T`) |
| `title` | String | Headline of the article or disclosure |
| `url` | URI | Source link for verification |
| `source` | String | Feed or publisher name |
| `published_at` | Timestamp (UTC) | Publication time used for session alignment |
| `ingested_at` | Timestamp (UTC) | Pipeline fetch timestamp |
| `raw_text` | String | Cleaned body text or summary fed to the LLM |

### 4.2 Extracted LLM Signal
| Field | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `article_id` | String | Foreign key referencing Raw News Item |
| `ticker` | String | Target ticker symbol |
| `sentiment_score` | Float | Range: `-1.0` (bearish) to `+1.0` (bullish) |
| `event_type` | Enum | `earnings`, `guidance`, `macro`, `product`, `risk`, `other` |
| `confidence` | Float | Range: `0.0` to `1.0` |
| `summary_bullet` | String | 1-sentence grounded summary |
| `model_version` | String | Identifier of the LLM used for reproducibility |

---

## 5. Evaluation Criteria

- **Horizon:** Swing trading (5 to 10 trading days forward return).
- **Baseline:** Qlib + LightGBM using price/volume features only.
- **Treatment:** Same model + aggregated daily LLM sentiment and event features.
- **Cost Assumption:** Realistic round-trip transaction cost and slippage applied inside the Qlib backtest.
- **Primary Metrics:** Sharpe Ratio, Max Drawdown, and Information Coefficient (IC).
- **Success Condition:** Producing a statistically valid, leak-free comparison between Baseline and Treatment (honestly reporting negative results if no edge exists).

---

## 6. Risks & Mitigations

| Risk | Mitigation |
| :--- | :--- |
| **Look-ahead bias** | Strictly align `published_at` to the *next* tradable session open; enforce via automated unit tests. |
| **LLM hallucination / malformed output** | Enforce schema validation with bounded retries; quarantine and log failed parses without crashing the batch. |
| **Sparse / noisy Japanese news** | Start with 10 high-coverage Core30 tickers; rely on public RSS/official disclosures and avoid aggressive scraping. |
| **Overfitting on small samples** | Keep the feature set small, use walk-forward validation, and track all experiments. |

---

## 7. Tech Stack & Quality Standards
- **Language & Tooling:** Python 3.12+, `uv`, Pydantic (for runtime contract validation), `pytest`, `ruff`
- **Storage:** SQLite / Parquet (local-first, zero cloud cost for MVP)
- **Quant Engine:** Microsoft Qlib + LightGBM
- **Runtime:** Docker Compose + daily scheduled batch