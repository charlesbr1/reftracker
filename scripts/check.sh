#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK 21 or newer}"
classes=$(mktemp -d)
trap 'rm -rf "$classes"' EXIT
src=src/main/java/reftracker/RefTracker.java
checkout=src/main/java/reftracker/PoolCheckout.java
# Compare the public handle signatures and JVM descriptors with the frozen API.
mkdir -p "$classes/reference" "$classes/current"
{ echo 'package reftracker;'; cat research/source/RefTracker.java; } > "$classes/RefTracker.java"
"$JAVA_HOME/bin/javac" --release 21 -g:none -d "$classes/reference" "$classes/RefTracker.java"
"$JAVA_HOME/bin/javac" --release 21 -g:none -d "$classes/current" "$src"
for version in reference current; do
    "$JAVA_HOME/bin/javap" -classpath "$classes/$version" -public -s 'reftracker.RefTracker$Borrow' > "$classes/$version.api"
done
cmp "$classes/reference.api" "$classes/current.api"
# Link the old text-only client against today's classes without recompiling it.
"$JAVA_HOME/bin/javac" --release 21 -cp "$classes/reference" -d "$classes/client" research/validation/LegacyClient.java
"$JAVA_HOME/bin/java" -ea -cp "$classes/current:$classes/client" reftracker.LegacyClient
"$JAVA_HOME/bin/javadoc" -quiet -Werror -Xdoclint:all -d "$classes/doc" "$src" "$checkout" \
    src/main/java/reftracker/package-info.java
"$JAVA_HOME/bin/javac" --release 21 -Xlint:all -Werror -d "$classes" "$src" "$checkout" \
    examples/WorkerHandoff.java examples/SpscWorkerHandoff.java examples/PoolExhaustion.java \
    research/validation/examples/WorkerHandoffChecks.java
python3 scripts/check-readme.py
"$JAVA_HOME/bin/java" -ea -cp "$classes" WorkerHandoff
"$JAVA_HOME/bin/java" -ea -cp "$classes" WorkerHandoffChecks
"$JAVA_HOME/bin/java" -ea -cp "$classes" SpscWorkerHandoff
"$JAVA_HOME/bin/java" -ea -cp "$classes" PoolExhaustion
sh research/validation/verifier.sh
