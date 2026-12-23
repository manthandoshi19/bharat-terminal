# UI_DESIGN.md — Bharat Terminal

## 1. Design Philosophy
**Bharat Terminal** is designed as an **institutional financial research terminal**, not a consumer brokerage or gamified retail app.
- **Information Density:** Maximize useful signal per viewport with compact tables, crisp borders, and minimal wasted whitespace.
- **Restrained Visuals:** No celebratory animations, gradients, or bright consumer cards. Color is reserved for market direction, status, and primary focus.
- **Original Identity:** Clean, modern Indian institutional aesthetic—do **not** copy Bloomberg branding, logos, or proprietary UI chrome.
- **Transparency:** A persistent, understated `SIMULATED DATA` indicator must be visible in the terminal chrome so presenters and viewers always know prototype data is simulated.

---

## 2. Dark Theme Palette
| Role | Hex | Usage |
|------|-----|-------|
| **Terminal Canvas** | `#0B0E14` | Main application background |
| **Panel Surface** | `#111622` | Cards, table containers, chart panels |
| **Elevated / Hover** | `#181F2E` | Active nav items, table row hover, modals |
| **Hairline Border** | `#232C3D` | 1px structural dividers and panel frames |
| **Primary Text** | `#E6EDF3` | Headings, ticker symbols, primary values |
| **Secondary Text** | `#8B949E` | Column headers, labels, timestamps |
| **Primary Accent** | `#38BDF8` | Active focus, primary actions, links |
| **Positive / Gain** | `#22C55E` | Positive price/return deltas |
| **Negative / Loss** | `#EF4444` | Negative price/return deltas |
| **Simulated / Warning** | `#F59E0B` | `SIMULATED` badge, triggered alert highlight |

---

## 3. Typography & Spacing
- **UI Sans:** `Inter`, `-apple-system`, `Segoe UI`, sans-serif for navigation, labels, and news text.
- **Financial Monospace:** `JetBrains Mono`, `ui-monospace`, monospace with `font-variant-numeric: tabular-nums` for **all** prices, percentages, volumes, ratios, and timestamps so columns align vertically.
- **Scale & Density:**
  - Base UI text: `13px` (`text-[13px]`)
  - Table cells: `12px` (`text-xs`) with compact row padding (`py-1.5 px-2.5`)
  - Panel titles: `12px` uppercase tracked (`tracking-wider font-semibold text-secondary`)
  - Spacing grid: `4px` / `8px` increments; `12px` (`gap-3`) between dashboard panels.

---

## 4. Sidebar Navigation & Keyboard-Friendly UX
- **Persistent Left Rail (`220px` expanded, `56px` collapsed):**
  1. Market Dashboard (`1`)
  2. Market Screener (`2`)
  3. Company Research (`3`)
  4. Watchlist & Alerts (`4`)
  5. News & Filings (`5`)
  6. AI Assistant (`6`)
  - Bottom rail: User session indicator + Logout.
  - (Login is a standalone centered terminal auth screen without the sidebar.)
- **Top Utility Bar (`44px` height):**
  - Compact simulated index strip (NIFTY 50, SENSEX, NIFTY BANK, INDIA VIX)
  - Quick ticker jump input (`/` or `Ctrl+K` focus)
  - `SIMULATED DATA` amber pill badge

---

## 5. Dashboard & Page Layouts
- **Market Dashboard:**
  - Top: Simulated Index Strip (4 compact metric tiles)
  - Main Left (70%): TradingView Lightweight Chart (benchmark index selector + timeframe buttons `1M`, `3M`, `6M`, `1Y`)
  - Main Right (30%): Sector Performance compact table
  - Bottom Split: Top Gainers / Top Losers dense tables
- **Screener / Watchlist / News:** Full-height filter toolbar above a high-density scrollable `DataTable` with sticky headers.
- **Company Research:** Header summary strip (symbol, simulated price, delta, sector, add-to-watchlist button) + 2-column split (Chart + Key Ratios/Financials).
- **AI Assistant:** Left thread list + main structured Q&A pane with monospace/markdown formatting and simulated-data context notice.

---

## 6. Reusable UI Components
- `TerminalShell`: Persistent sidebar + top utility bar + main scroll viewport.
- `SimulatedDataBadge`: Compact amber indicator (`SIMULATED`) with tooltip.
- `MetricCard`: Compact KPI/index tile with tabular value and delta pill.
- `DataTable`: Typed, sortable, dense table with sticky header and tabular-nums alignment.
- `PriceChart`: TradingView Lightweight Charts wrapper with dark theme and `ResizeObserver`.
- `StatusPill`: Semantic badge for positive/negative/neutral/alert states.
- `EmptyState` / `ErrorBanner`: Clean inline feedback without modal spam.

---

## 7. Responsive Behavior
- **Desktop (`>= 1280px`):** Full multi-panel grid and expanded `220px` sidebar.
- **Tablet (`768px – 1279px`):** Sidebar collapses to `56px` icon rail; 2-column grids stack cleanly.
- **Mobile (`< 768px`):** Top bar drawer toggle for navigation; tables wrap in `overflow-x-auto` containers so financial columns never crush or overlap.
