# Deploying VOID (Frontend + Backend) on Vercel

Deploy **VOID** as two separate Vercel projects connected to the same Git repository (`https://github.com/VOID-IND/void-core`):

---

Confirm both Vercel projects are connected to the organization repository and that the Vercel team supports deployment from private GitHub organization repositories. See the [platform audit](state/PLATFORM_AUDIT.md#cost-and-deployment-constraints) and [Vercel Git integration](https://vercel.com/docs/git).

## 1. Deploy the Backend (`apps/api`)

1. In Vercel, click **Add New → Project** and import your `void` repository.
2. Set **Root Directory** to `apps/api`.
3. Vercel automatically detects `apps/api/vercel.json`, `api/index.py`, and `requirements.txt`.
4. Add the following **Environment Variables** in Vercel Project Settings:
   - `ENVIRONMENT`: `production`
   - `DATABASE_URL`: your Supabase Session Pooler `postgresql+asyncpg://...` string
   - `DATABASE_URL_SYNC`: your Supabase Session Pooler `postgresql+psycopg2://...` string
   - `JWT_SECRET_KEY`: strong random secret
   - `GEMINI_API_KEY`: your Google AI Studio API key
   - `VOID_AGENT_PASSWORD`: your secret password for unlocking Void Agent
   - `GOOGLE_CLIENT_ID`: your Google OAuth Client ID
   - `GOOGLE_CLIENT_SECRET`: your Google OAuth Client Secret
   - `GOOGLE_REDIRECT_URI`: `https://<your-api-project>.vercel.app/api/v1/auth/google/callback`
   - `FRONTEND_ORIGIN`: `https://<your-web-project>.vercel.app` (update once frontend is deployed)
   - `RESEND_API_KEY` / `SMTP_*` (if using email invites/verification in production)
5. Deploy and verify `https://<your-api-project>.vercel.app/health` returns a response with `"status": "healthy"`.

---

## 2. Deploy the Frontend (`apps/web`)

1. In Vercel, click **Add New → Project** and import the same `void` repository.
2. Set **Root Directory** to `apps/web` (Framework Preset: **Next.js**).
3. Add the following **Environment Variables**:
   - `NEXT_PUBLIC_API_URL`: `https://<your-api-project>.vercel.app/api/v1`
   - `NEXT_PUBLIC_APP_URL`: `https://<your-web-project>.vercel.app`
4. Deploy!

---

## 3. Post-Deploy Wiring (OAuth & CORS)

1. Copy your deployed frontend URL (`https://<your-web-project>.vercel.app`) into the **backend** Vercel project's `FRONTEND_ORIGIN` env var and redeploy the backend.
2. In **Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client**:
   - Add `https://<your-api-project>.vercel.app/api/v1/auth/google/callback` to **Authorized redirect URIs**.
   - Add `https://<your-web-project>.vercel.app` to **Authorized JavaScript origins**.

## Code apps (ADR 0030)

1. Run `alembic upgrade head` against production to apply `0034_app_dev_sessions`.
2. On the API project, set `APP_RUNTIME_ENABLED=true`, plus `DEV_SESSIONS_ENABLED=true` for `void dev --live`. These need the existing hosted extension platform settings (`PRIVATE_APP_REGISTRY_ENABLED`, `HOSTED_EXTENSION_PLATFORM_ENABLED` and `HOSTED_EXTENSION_FRONTEND_ORIGIN`).
3. Redeploy the API, then the web app. The web app needs no new variables.
4. Redeploy VOID Control and the build worker (`bash deploy/build-worker/stage.sh`).

Packages stay under 4 MiB, so they fit the 4.5 MB Vercel request and response limit.

