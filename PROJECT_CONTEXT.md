# PROJECT_CONTEXT.md — Bharat Terminal

## 1. Product Vision
**Bharat Terminal** is a prototype Indian financial research and analytics terminal built for presentation at **Vibrant Gujarat, Ahmedabad**.

It demonstrates how an institutional-grade equity research workspace tailored for Indian capital markets (NSE/BSE-listed equities, macro indicators, corporate filings, and AI-assisted research) can be delivered as a fast, keyboard-friendly, web-native terminal.

> **Prototype Disclaimer:** This is a one-day development prototype, not a production trading or brokerage platform. All market prices, index values, financial ratios, news items, and corporate filings shown in the prototype are **SIMULATED** and clearly labelled as such in the UI and API responses.

---

## 2. Target Users
- **Institutional Equity Analysts & Portfolio Managers:** Researching Indian equities, screening fundamentals, and tracking sector/index movements.
- **PMS / AIF & Family Office Desks:** Monitoring concentrated watchlists, price alerts, and corporate announcements.
- **Corporate Finance & Treasury Teams:** Benchmarking peer valuation multiples and reviewing macro/market context.
- **Vibrant Gujarat Stakeholders & Investors:** Evaluating a modern, modular "Make in India" financial technology showcase.

---

## 3. Seven Core Modules

| # | Module | Purpose |
|---|--------|---------|
| 1 | **Login** | Secure session authentication (Argon2id + JWT) to access personalized watchlists, alerts, and research history. |
| 2 | **Market Dashboard** | High-density overview of simulated Indian market indices, sector performance, market breadth, top movers, and an interactive TradingView Lightweight Chart. |
| 3 | **Market Screener** | Multi-criteria filtering and sorting across simulated Indian equities (sector, market cap, P/E, ROE, dividend yield, 52-week range). |
| 4 | **Company Research** | Deep-dive single-stock view: interactive price/volume chart, key valuation & financial ratios, simulated quarterly/annual financials, and company profile. |
| 5 | **Watchlist & Price Alerts** | User-specific saved tickers with simulated live-style quotes and configurable target price/percentage alert rules. |
| 6 | **News & Filings** | Chronological feed of simulated market news, RBI/SEBI-style macro updates, and corporate exchange filings with category and ticker filters. |
| 7 | **AI Research Assistant** | Conversational research workspace backed by the server (prepared for future **OmniRoute** LLM integration) to summarize fundamentals, compare peers, and draft research notes. |

---

## 4. Features and User Journeys

### Journey A: Analyst Morning Briefing
1. User signs in via **Login** (`/login`).
2. Lands on **Market Dashboard** (`/dashboard`) to check simulated NIFTY 50, SENSEX, NIFTY BANK, sector performance, and intraday/historical index chart.
3. Switches to **News & Filings** (`/news`) to scan overnight simulated corporate announcements and filter by sector or impact.

### Journey B: Idea Generation to Deep Dive
1. User opens **Market Screener** (`/screener`).
2. Filters simulated stocks by Sector (e.g., IT, Banking, Pharma, Energy), P/E ceiling, and minimum ROE.
3. Clicks a ticker row to open **Company Research** (`/company/:symbol`), inspecting the TradingView candlestick/area chart, valuation ratios, and simulated financial statements.
4. Adds the stock to a watchlist and sets a target price alert in **Watchlist & Price Alerts** (`/watchlist`).

### Journey C: AI-Assisted Synthesis
1. From **AI Research Assistant** (`/assistant`), the user asks a research question (e.g., comparing two simulated companies or summarizing recent simulated filings).
2. The backend routes the request through a dedicated AI service layer (stubbed/simulated in the prototype, designed for **OmniRoute** integration) and persists conversation history per user.

---

## 5. Prototype Limitations
- **Simulated Data Only:** No live NSE/BSE/MCX or vendor market data feeds; all datasets are seeded locally and labelled `SIMULATED`.
- **No Order Execution:** Read-only research and analytics; no broker connectivity, order routing, or portfolio accounting.
- **One-Day Scope:** Single-node SQLite database, synchronous/simple background logic, and basic in-memory rate limiting.
- **AI Stub:** OmniRoute integration is architected at the backend boundary but not connected to live external LLM providers during Phase 1/prototype without explicit API keys.
- **Desktop-First Terminal:** Optimized for 1280px+ institutional displays with graceful responsive collapse on smaller screens.
