#!/bin/sh
set -eu
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK 21+}"
: "${LEAN:?Set LEAN to the absolute path to Lean 4.8}"
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT
find "$here/../../src/main/java" -name '*.java' -exec "$JAVA_HOME/bin/javac" --release 21 -g:none -d "$build" {} +
PYTHONDONTWRITEBYTECODE=1 python3 "$here/lift.py" "$JAVA_HOME/bin/javap" "$build" "$build/Lifted.lean"
if [ -n "${REFTRACKER_JAR:-}" ]; then
    PYTHONDONTWRITEBYTECODE=1 python3 "$here/check_jar.py" "$JAVA_HOME/bin/javap" "$build" "$REFTRACKER_JAR"
fi
cp "$here"/*.lean "$here/../ordre/CheckoutKey.lean" "$here/../ordre/Reutilisation.lean" \
    "$here/../preuve/OwnedCounter.lean" "$here/../validation/PhysicalPins.lean" "$build/"
cd "$build"
export LEAN_PATH="$build"
for module in CheckoutKey Reutilisation OwnedCounter PhysicalPins Volatile JointHistory Synchronization MemoryBoundary Exclusive OutstandingCAS Trace JvmPaths Lifted CloneState CapturedReceiver ProbeBudget BudgetProjection ProbeCalls ProbeExecution LiveThreads ProbeDecoder PoolContracts Contracts Values Refinement KeyOrigin ActivationTrace Progress Retirement ReturnExecution CloseRefinement CheckoutRights JavaReturns PendingReturns CallbackPrefix ReturnMemory ReturnProjection CounterDecoder ReadyOrigin RearmReturns RevivalPin FallbackFrames BorrowClose; do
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
