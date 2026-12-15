#!/bin/bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
tar xf build/fnos/mediaflow.fpk -C "$work"
cd "$work"
tar xzf app.tgz
test -x cmd/main
test -s bin/web/index.html
bin/mediaflow --gallery_dl --version
bin/mediaflow --yt_dlp --version
answer=$(echo https://example.org/ | bin/engine/bun bin/engine/parse.js) || test "$?" = 1
grep -q UNSUPPORTED_PLATFORM <<<"$answer"
export TRIM_PKGVAR="$work/var" TRIM_PKGETC="$work/etc" TRIM_APPDEST="$work"
export TRIM_DATA_SHARE_PATHS="$work/media" MF_HOST=127.0.0.1
export TRIM_SERVICE_PORT=18087
mf_password=$(openssl rand -hex 24)
export mf_password
mkdir -p var media
cmd/install_callback
trap 'cmd/main stop || true; rm -rf "$work"' EXIT
cmd/main start || { cat var/service.log; exit 1; }
cmd/main status
curl -fsS --retry 5 --retry-connrefused --retry-delay 1 http://127.0.0.1:18087/health
curl -fsS -H "Authorization: Bearer $mf_password" http://127.0.0.1:18087/api/list >/dev/null
cmd/main stop
if cmd/main status; then exit 1; else test "$?" = 3; fi
