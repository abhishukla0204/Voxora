# Voxora Web Studio (Next.js)

Thin, zero-login-wall WebRTC frontend for Voxora using Next.js App Router, Tailwind CSS v4, and `@livekit/components-react`.

## Setup

```powershell
Copy-Item .env.local.example .env.local
# Set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET (same as ../agent/.env.local)
npm install
npm run dev
```

Make sure the Python agent worker is running (`cd ../agent && uv run python agent.py dev`) or deployed on LiveKit Cloud (`agent_name="voxora"`).

## Scripts
- `npm run dev` — local dev server (`http://localhost:3000`)
- `npm run typecheck` — TypeScript check
- `npm run build` — production build (used by Vercel)
