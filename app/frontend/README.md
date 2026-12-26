# Web UI

The single-page app of RST AI Copilot for Prometheus: React 19, TypeScript, Vite,
Tailwind CSS 4 and TanStack Router. The gateway serves the build under `/v2`.

## Develop

```bash
# 1. the gateway on :8000 (from app/)
python -m uvicorn backend.main:app --port 8000

# 2. the dev server on :5173 (from app/frontend)
npm ci
npm run dev        # http://localhost:5173/v2/
```

The dev server proxies the API to the gateway, so everything is same-origin.
`VITE_API_TARGET` points it at another gateway, `VITE_PORT` changes the port.

## Check and build

```bash
npm run typecheck
npm run lint
npm test
npm run build      # dist/, picked up by the gateway when it starts
```

## Where things are

| Folder | Content |
|---|---|
| `src/routes` | one file per route; `routeTree.gen.ts` is generated from it |
| `src/pages` | the pages the routes load |
| `src/components` | shared components; `ui` comes from shadcn/ui and `reui` from ReUI |
| `src/lib` | API client, formatting and state helpers, with their tests |
| `src/locales` | all interface text, Chinese and English side by side |

Interface text never goes into a component: add a key to the right file in
`src/locales`, in both languages. `src/lib/features.ts` mirrors the Enterprise
feature IDs in `app/backend/editions.py`; a test keeps them in step.
