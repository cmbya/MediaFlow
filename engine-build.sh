#!/bin/bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
here=$PWD
npm ci --prefix engine --ignore-scripts --no-audit --no-fund
npm install --prefix "$work" --ignore-scripts --no-audit --no-fund @oven/bun-linux-x64-baseline@1.3.10
cp "$work/node_modules/@oven/bun-linux-x64-baseline/bin/bun" engine/bun
chmod +x engine/bun
mkdir "$work/src"
curl --retry 4 -fsSL https://codeload.github.com/hey-yx/allparse/tar.gz/refs/tags/v1.0.4 | tar xz -C "$work/src" --strip-components=1
cp entry.ts "$work/src"
cd "$work/src"
"$here/engine/bun" install --frozen-lockfile --ignore-scripts
cp -r "$here"/engine/node_modules/impit* node_modules/
"$here/engine/bun" test tests/unit/{douyin,kuaishou,instagram}*
"$here/engine/bun" build entry.ts --target=bun --external impit --outfile="$here/engine/parse.js"
