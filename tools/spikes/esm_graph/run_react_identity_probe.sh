#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
npm install --prefix "$TMP" --no-audit --no-fund --ignore-scripts react@18.2.0 react-dom@18.2.0 >&2
cp -a "$TMP/node_modules/react" "$TMP/node_modules/react-copy"
node "$ROOT/react_identity_probe.mjs" "$TMP/node_modules"
