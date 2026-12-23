# Bharat Terminal — Frontend

React + TypeScript + Vite client for Bharat Terminal.

## Scripts

```powershell
npm install
npm run dev      # Vite dev server, http://localhost:5173
npm run build    # Type-check (tsc -b) and production build
npm run lint     # Oxlint
npm run preview  # Preview the production build
```

## Configuration

The API base URL defaults to `http://localhost:8000`. To override it, create a
local `.env` in this folder (never commit it):

```dotenv
VITE_API_BASE_URL=http://localhost:8000
```

See the root `README.md` for full-stack setup and architecture notes.
