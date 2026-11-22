#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p .temp/_dev
export UV_CACHE_DIR="$ROOT/.temp/_dev/uv-cache"
export UV_PYTHON_INSTALL_DIR="$ROOT/.python"

if [ ! -x ".venv/bin/python" ]; then
  echo "Creating Python 3.12 venv (uv)..."
  if command -v uv >/dev/null 2>&1; then
    uv python install 3.12
    uv venv --python 3.12 .venv
  else
    python3.12 -m venv .venv
  fi
fi

.venv/bin/pip install --no-cache-dir -r backend/requirements.txt

echo "Installing Node dependencies..."
cd desktop
export npm_config_cache="$ROOT/.temp/_dev/npm-cache"
export npm_config_omit=""
export ELECTRON_CACHE="$ROOT/.temp/_dev/electron-cache"
export ELECTRON_MIRROR="https://npmmirror.com/mirrors/electron/"
npm install --include=dev --no-audit --no-fund
echo "Done. Run: cd desktop && npm run dev"
