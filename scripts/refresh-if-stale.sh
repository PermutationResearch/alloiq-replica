#!/usr/bin/env bash
# Run the pipeline when latest.json is older than the stale threshold (weekdays).
# Use from login hook, cron, or Cursor loop: */30 * * * 1-5 ...
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
VENV_PY="$ROOT/.venv/bin/python3"
PYTHON="python3"
if [[ -x "$VENV_PY" ]]; then
  PYTHON="$VENV_PY"
fi

MAX_AGE_HOURS="${THELMA_MAX_AGE_HOURS:-20}"
DATA_FILE="$ROOT/public/data/latest.json"

if [[ ! -f "$DATA_FILE" ]]; then
  echo "No $DATA_FILE — running postmarket pipeline."
  exec "$ROOT/scripts/run-pipeline.sh" postmarket all
fi

read -r KIND AGE_HOURS <<EOF
$("$PYTHON" <<PY
import json
from datetime import datetime, timezone
from pathlib import Path

path = Path("$DATA_FILE")
data = json.loads(path.read_text())
site = data.get("site") or {}
built = site.get("built_at")
max_age = float(site.get("stale_status", {}).get("max_age_hours") or $MAX_AGE_HOURS)
age_h = 999.0
if built:
    try:
        ts = datetime.fromisoformat(built.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age_h = (datetime.now(timezone.utc) - ts).total_seconds() / 3600.0
    except ValueError:
        age_h = 999.0
# Weekday 0=Mon … 4=Fri in Python; Sunday full weekly if very stale
dow = datetime.now().weekday()
if age_h < max_age:
    kind = "skip"
elif dow == 6 and age_h >= 48:
    kind = "weekly"
elif dow <= 4:
    hour = datetime.now().hour
    kind = "postmarket" if hour >= 12 else "premarket"
else:
    kind = "postmarket"
print(kind, f"{age_h:.2f}")
PY
)
EOF

echo "Data age: ${AGE_HOURS}h (threshold ${MAX_AGE_HOURS}h)"

if [[ "$KIND" == "skip" ]]; then
  echo "Fresh enough — no pipeline run."
  exit 0
fi

echo "Stale — running pipeline kind=$KIND"
exec "$ROOT/scripts/run-pipeline.sh" "$KIND" all
