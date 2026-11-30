#!/bin/sh
set -eu
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK 21+}"
: "${LEAN:?Set LEAN to the absolute path to Lean 4.8}"
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
"$JAVA_HOME/bin/javac" --release 21 -g:none -d "$build" "$here/../../src/main/java/reftracker/RefTracker.java"
PYTHONDONTWRITEBYTECODE=1 python3 "$here/lift.py" "$JAVA_HOME/bin/javap" "$build" "$build/Lifted.lean"
cp "$here/Values.lean" "$here/Volatile.lean" "$here/Progress.lean" "$here/Pins.lean" "$here/JvmPaths.lean" "$here/Contracts.lean" "$here/Trace.lean" "$here/Refinement.lean" "$here/../ordre/CheckoutKey.lean" "$here/../ordre/Reutilisation.lean" "$here/../preuve/OwnedCounter.lean" "$here/../validation/PhysicalPins.lean" "$build/"
cd "$build"
export LEAN_PATH="$build"
for module in CheckoutKey Reutilisation OwnedCounter PhysicalPins Pins Volatile Trace JvmPaths Lifted Contracts Values Refinement Progress; do
    "$LEAN" -DwarningAsError=true -o "$module.olean" "$module.lean"
done

for replay in Replay_*.lean; do
    echo "Checking $replay"
    "$LEAN" -DwarningAsError=true "$replay"
done

case "${1:-}" in
    "") ;;
    --mutations)
        PYTHONDONTWRITEBYTECODE=1 python3 "$here/mutations.py" "$here" "$build" ;;
    *) echo "Usage: sh verify.sh [--mutations]" >&2; exit 2 ;;
esac
