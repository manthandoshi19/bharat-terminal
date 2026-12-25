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

## 3. Implemented workflows

- Register at /register and sign in at /login. Session restoration, logout and logout-all are available. An upgrade from legacy bearer tokens requires one new login.
- Review simulated indices and history on /dashboard. Filter equities on /screener and open /company/:symbol for company research and charts.
- Manage lists, items and ABOVE or BELOW target rules on /watchlist. Rules are stored only.
- Browse /news and open /news/:newsId for simulated filings and news.
- Manage private conversations on /assistant. Generating a response uses the backend Gemini integration and needs a configured provider. Treat generated content as fallible research assistance.

## 4. Phase boundaries

Phase 4.5 covers server-managed sessions and reliability work. Phase 5 remains pending, including automatic price evaluation and notifications. No external market data, broker integration or order execution is included. Shared rate limits, operational monitoring, database scaling and production hardening remain deployment work. See README.md for local setup.
