#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
stage=$(mktemp -d "${TMPDIR:-/tmp}/void-build-worker.XXXXXX")
mkdir -p "$stage/worker/apps/api" "$stage/worker/packages/vdk/bin"
cp "$root/deploy/build-worker/vercel.json" "$stage/vercel.json"
cp "$root/deploy/build-worker/Dockerfile" "$stage/worker/Dockerfile"
cp "$root/apps/api/requirements.txt" "$stage/worker/apps/api/requirements.txt"
rsync -r --include='*/' --include='*.py' --exclude='*' --prune-empty-dirs \
  "$root/apps/api/src/" "$stage/worker/apps/api/src/"
cp "$root/packages/vdk/"{package.json,index.mjs} "$stage/worker/packages/vdk/"
cp "$root/packages/vdk/bin/void-vdk.mjs" "$stage/worker/packages/vdk/bin/"
printf '%s\n' "$stage"
