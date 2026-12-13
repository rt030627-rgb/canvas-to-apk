#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
DESKTOP="$ROOT/desktop"
VENV="$ROOT/.venv-desktop-build"

for program in python3 node npm cargo rustc pkg-config; do
  if ! command -v "$program" >/dev/null 2>&1; then
    echo "Required tool not found: $program" >&2
    exit 1
  fi
done

python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' || {
  echo "Python 3.11 or newer is required." >&2
  exit 1
}

if ! pkg-config --exists webkit2gtk-4.1; then
  cat >&2 <<'EOF'
Tauri's Linux development libraries are missing. On Ubuntu/Debian install:
  sudo apt-get install build-essential curl wget file libxdo-dev libssl-dev \
    libayatana-appindicator3-dev librsvg2-dev libwebkit2gtk-4.1-dev patchelf pkg-config
For AppImage packaging, install the distribution's libfuse2 package as well.
EOF
  exit 1
fi

if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/python" -m pip install --upgrade pip
"$VENV/bin/python" -m pip install -e "$ROOT[web]" pyinstaller

export C2A_PYTHON="$VENV/bin/python"
cd "$DESKTOP"
npm ci
npm run tauri -- build --bundles deb,appimage --ci

printf 'Linux .deb and AppImage output: %s\n' "$DESKTOP/src-tauri/target/release/bundle"
