#!/usr/bin/env bash
# Numbers, tables and plots from data/, then the PDF.   Needs tectonic (or TECTONIC=/path/to/tectonic).
#   report/build.sh          everything
#   report/build.sh --tex    LaTeX only
set -euo pipefail
cd "$(dirname "$0")"
[ "${1:-}" = "--tex" ] || ../.venv/bin/python make_numbers.py
"${TECTONIC:-tectonic}" -X compile main.tex --keep-logs
mv main.pdf Group10_Finalreport.pdf
echo "report/Group10_Finalreport.pdf"
