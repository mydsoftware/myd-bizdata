#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
if [ "$#" -ne 1 ]; then
  echo "استفاده: validate_capture.sh /مسیر/فایل.json"
  exit 2
fi
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
python "$SCRIPT_DIR/validate_capture.py" "$1"
