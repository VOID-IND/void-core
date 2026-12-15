#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
demo=$(mktemp -d "${TMPDIR:-/tmp}/void-canvas.XXXXXX")
pg_port=${VOID_CANVAS_PG_PORT:-55436}
api_port=${VOID_CANVAS_API_PORT:-8316}
web_port=${VOID_CANVAS_WEB_PORT:-3316}
for port in "$pg_port" "$api_port" "$web_port"; do
  if [[ ! "$port" =~ ^[1-9][0-9]{0,4}$ ]] || (( port > 65535 )); then
    printf 'Invalid demo port: %s\n' "$port" >&2
    exit 1
  fi
done
api_pid=
web_pid=

cleanup() {
  if [[ -n "$web_pid" ]]; then kill "$web_pid" 2>/dev/null || true; fi
  if [[ -n "$api_pid" ]]; then kill "$api_pid" 2>/dev/null || true; fi
  pg_ctl -D "$demo/postgres" stop -m fast -w >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

PGPASSWORD=$(openssl rand -hex 24)
export PGPASSWORD
printf '%s\n' "$PGPASSWORD" > "$demo/pg-password"
initdb -D "$demo/postgres" -U void_canvas --auth-local=trust --auth-host=scram-sha-256 \
  --pwfile="$demo/pg-password" --no-locale -E UTF8 > "$demo/initdb.log"
rm "$demo/pg-password"
pg_ctl -D "$demo/postgres" -l "$demo/postgres.log" -o "-h 127.0.0.1 -p $pg_port -k $demo" start -w
createdb -h 127.0.0.1 -p "$pg_port" -U void_canvas void_canvas_demo

if [[ "${VOID_LATTICE_DEMO:-0}" == 1 ]]; then
  export LATTICE_DISTRIBUTED_ENABLED=true
fi
export ENVIRONMENT=development PRIVATE_APP_REGISTRY_ENABLED=true JWT_SECRET_KEY
JWT_SECRET_KEY=$(openssl rand -hex 32)
export DATABASE_URL="postgresql+asyncpg://void_canvas:$PGPASSWORD@127.0.0.1:$pg_port/void_canvas_demo"
export DATABASE_URL_SYNC="postgresql://void_canvas:$PGPASSWORD@127.0.0.1:$pg_port/void_canvas_demo"
export NEXT_PUBLIC_API_URL="http://127.0.0.1:$api_port/api/v1"
export NEXT_PUBLIC_APP_URL="http://127.0.0.1:$web_port" FRONTEND_ORIGIN="http://127.0.0.1:$web_port"
export NEXT_PUBLIC_PRIVATE_APP_HOST_ENABLED=true NEXT_PUBLIC_LOCAL_APP_CATALOG_ENABLED=true
export SUPABASE_URL= SUPABASE_ANON_KEY= SUPABASE_SERVICE_ROLE_KEY= GEMINI_API_KEY= VOID_AGENT_PASSWORD=
export GOOGLE_CLIENT_ID= GOOGLE_CLIENT_SECRET= RESEND_API_KEY= SMTP_HOST=
export SANDBOXED_EXTENSION_UI_ENABLED=false NEXT_PUBLIC_SANDBOXED_EXTENSION_UI_ENABLED=false
if [[ "${VOID_LATTICE_DEMO:-0}" == 1 && -f ../apps/orbit-repository/void.manifest.json ]]; then
  export SANDBOXED_EXTENSION_UI_ENABLED=true NEXT_PUBLIC_SANDBOXED_EXTENSION_UI_ENABLED=true
fi
if [[ "${VOID_SANDBOX_DEMO:-0}" == 1 ]]; then
  export SANDBOXED_EXTENSION_UI_ENABLED=true NEXT_PUBLIC_SANDBOXED_EXTENSION_UI_ENABLED=true
  node apps/api/tests/fixtures/sandbox-panel/stage.mjs "$demo/sandbox-panel"
fi

export APP_RUNTIME_ENABLED=false DEV_SESSIONS_ENABLED=false
if [[ "${VOID_APP_RUNTIME_DEMO:-0}" == 1 ]]; then
  # Code apps built with @void-platform/cli, plus `void dev --live` sessions.
  export APP_RUNTIME_ENABLED=true DEV_SESSIONS_ENABLED=true
fi
export CENTRAL_MARKETPLACE_ENABLED=false NEXT_PUBLIC_CENTRAL_MARKETPLACE_ENABLED=false HOSTED_EXTENSION_PLATFORM_ENABLED=false
export PRIVATE_MARKETPLACE_ENABLED=false NEXT_PUBLIC_PRIVATE_MARKETPLACE_ENABLED=false
export DEVELOPER_PORTAL_ENABLED=false NEXT_PUBLIC_DEVELOPER_PORTAL_ENABLED=false
export GITHUB_BUILDS_ENABLED=false NEXT_PUBLIC_GITHUB_BUILDS_ENABLED=false
export MARKETPLACE_GITHUB_TOKEN= MARKETPLACE_GITHUB_REPOSITORIES='{}'
api_dir=apps/api
api_app=src.main:app
if [[ "${VOID_GITHUB_BUILD_DEMO:-0}" == 1 ]]; then
  export GITHUB_BUILDS_ENABLED=true NEXT_PUBLIC_GITHUB_BUILDS_ENABLED=true
  VOID_DEVELOPER_DEMO=1
fi
if [[ "${VOID_MARKETPLACE_DEMO:-0}" == 1 || "${VOID_DEVELOPER_DEMO:-0}" == 1 ]]; then
  export PRIVATE_MARKETPLACE_ENABLED=true NEXT_PUBLIC_PRIVATE_MARKETPLACE_ENABLED=true
  export MARKETPLACE_GITHUB_REPOSITORIES='{"examples.note-board":"void-ind/marketplace-demo-source"}'
  api_dir=apps/api/tests/fixtures
  api_app=marketplace_demo:app
fi
if [[ "${VOID_DEVELOPER_DEMO:-0}" == 1 ]]; then
  export DEVELOPER_PORTAL_ENABLED=true NEXT_PUBLIC_DEVELOPER_PORTAL_ENABLED=true
fi
if [[ "${VOID_CANVAS_INTELLIGENCE_DEMO:-0}" == 1 ]]; then
  export VOID_AGENT_PASSWORD=void-local-intelligence
  api_dir=apps/api/tests/fixtures
  api_app=intelligence_demo:app
  printf 'Local Intelligence unlock password: %s\n' "$VOID_AGENT_PASSWORD"
fi

(cd apps/api && .venv/bin/python -m alembic upgrade head)
read -r workspace_a workspace_b seed_token <<< "$(PYTHONPATH=apps/api apps/api/.venv/bin/python examples/orbit-canvas/seed_local.py)"
PYTHONPATH=apps/api apps/api/.venv/bin/python -m uvicorn --app-dir "$api_dir" "$api_app" --host 127.0.0.1 --port "$api_port" > "$demo/api.log" 2>&1 &
api_pid=$!

for attempt in $(seq 1 60); do
  if curl --fail --silent "http://127.0.0.1:$api_port/health" >/dev/null; then break; fi
  if ! kill -0 "$api_pid" 2>/dev/null || [[ "$attempt" == 60 ]]; then
    cat "$demo/api.log" >&2
    exit 1
  fi
  sleep 1
done
if [[ "$DEVELOPER_PORTAL_ENABLED" == true ]]; then
  node packages/vdk/bin/void-vdk.mjs pack apps/api/tests/fixtures/note-board "$demo/orbit-canvas.voidapp"
  printf '\nPublisher login: marketplace-publisher@example.com / void-local-canvas\nRelease package: %s\n' "$demo/orbit-canvas.voidapp"
elif [[ "$PRIVATE_MARKETPLACE_ENABLED" == true ]]; then
  VOID_ACCESS_TOKEN="$seed_token" node packages/vdk/bin/void-vdk.mjs submit-local \
    apps/api/tests/fixtures/note-board "$NEXT_PUBLIC_API_URL" "$workspace_a" \
    void-ind/marketplace-demo-source 1111111111111111111111111111111111111111
else
  for workspace in "$workspace_a" "$workspace_b"; do
    VOID_ACCESS_TOKEN="$seed_token" node packages/vdk/bin/void-vdk.mjs offer-local \
      examples/orbit-canvas "$NEXT_PUBLIC_API_URL" "$workspace"
    if [[ "${VOID_LATTICE_DEMO:-0}" == 1 ]]; then
      for app in ../apps/orbit-snippets ../apps/orbit-repository; do
        if [[ -f "$app/void.manifest.json" ]]; then
          VOID_ACCESS_TOKEN="$seed_token" node packages/vdk/bin/void-vdk.mjs offer-local \
            "$app" "$NEXT_PUBLIC_API_URL" "$workspace"
        fi
      done
    fi
    if [[ "${VOID_SANDBOX_DEMO:-0}" == 1 ]]; then
      VOID_ACCESS_TOKEN="$seed_token" node packages/vdk/bin/void-vdk.mjs offer-local \
        "$demo/sandbox-panel" "$NEXT_PUBLIC_API_URL" "$workspace"
    fi
    if [[ "${VOID_APP_RUNTIME_DEMO:-0}" == 1 && -n "${VOID_APP_DIR:-}" ]]; then
      # Offer a built code app (run `void build` in it first) so it can be installed from Market.
      VOID_ACCESS_TOKEN="$seed_token" node packages/vdk/bin/void-vdk.mjs offer-local \
        "$VOID_APP_DIR" "$NEXT_PUBLIC_API_URL" "$workspace"
    fi
  done
fi

printf '\nOpen %s/login\nLocal login: canvas-owner@example.com / void-local-canvas\nLogs: %s\n\n' "$NEXT_PUBLIC_APP_URL" "$demo"
web_dir=apps/web
if [[ "${VOID_CANVAS_INTELLIGENCE_DEMO:-0}" == 1 ]]; then
  web_dir="$demo/apps/web"
  mkdir -p "$web_dir" "$demo/packages/app-specification"
  cp packages/app-specification/manifest-v1.schema.json "$demo/packages/app-specification/"
  cp -R apps/web/{src,public} "$web_dir/"
  cp apps/web/{next.config.ts,next-env.d.ts,package.json,postcss.config.mjs,tailwind.config.ts,tsconfig.json} "$web_dir/"
  ln -s "$PWD/apps/web/node_modules" "$web_dir/node_modules"
fi
(cd "$web_dir" && exec node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port "$web_port") > "$demo/web.log" 2>&1 &
web_pid=$!
wait "$web_pid"
