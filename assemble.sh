#!/bin/bash
set -euo pipefail
mkdir -p build/fnos
cp -a fnos/. build/fnos/
mkdir -p build/fnos/app/bin
cp -a dist/mediaflow/. engine web build/fnos/app/bin/
cd build/fnos
fnpack build
