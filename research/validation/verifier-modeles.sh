#!/bin/sh
set -eu
cd "$(dirname "$0")"
: "${LEAN:?Set LEAN to the Lean 4.8 executable}"
for src in PhysicalPins.lean WeakAdmission.lean Revival.lean; do "$LEAN" "$src"; done
for scenario in reuse multiple; do python3 explorer.py --variant cas-first --case "$scenario"; done
for mutant in omit-mark ignore-mark ignore-pins skip-revalidation skip-close-cas; do
    python3 explorer.py --variant cas-first --mutant "$mutant"
done
