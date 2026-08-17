#!/usr/bin/env bash
# Lance l'assistant depuis le repo sans installation prealable (python -m src.main).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
PYTHON="./.venv/bin/python3"
[ -x "$PYTHON" ] || PYTHON="python3"
exec "$PYTHON" -m src.main "$@"
