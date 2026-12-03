# EnergiQ frontend

Next.js (App Router) + React + TypeScript. All data comes from the EnergiQ FastAPI backend; authentication uses HttpOnly cookies set by the API.

```bash
npm ci
npm run dev                      # http://localhost:3000
npm run build && npm start       # production
npx tsc --noEmit                 # type check
```

`NEXT_PUBLIC_API_URL` defaults to `http://localhost:8000/api`.

- `app/` routes: `(user)/` uses the user shell, `admin/` the admin shell; auth pages at the root.
- `src/lib/api.ts` API client (CSRF header, single-flight token refresh), `types.ts` API types and validation, `format.ts` formatting.
- `src/state/energiq-context.tsx` session, buildings, cross-tab sync and retrieval polling.
- `src/features/` one folder per screen.
