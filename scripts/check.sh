#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK 21 or newer}"
classes=$(mktemp -d)
trap 'rm -rf "$classes"' EXIT
src=src/main/java/reftracker/RefTracker.java
# Compare compiled bodies with the frozen benchmark input, allowing Javadoc and a package.
mkdir -p "$classes/reference" "$classes/current"
{ echo 'package reftracker;'; cat research/source/RefTracker.java; } > "$classes/RefTracker.java"
"$JAVA_HOME/bin/javac" --release 21 -g:none -d "$classes/reference" "$classes/RefTracker.java"
"$JAVA_HOME/bin/javac" --release 21 -g:none -d "$classes/current" "$src"
diff -r "$classes/reference" "$classes/current"
"$JAVA_HOME/bin/javadoc" -quiet -Werror -Xdoclint:all -d "$classes/doc" "$src" src/main/java/reftracker/package-info.java
"$JAVA_HOME/bin/javac" --release 21 -Xlint:all -Werror -d "$classes" "$src" examples/WorkerHandoff.java
python3 scripts/check-readme.py
"$JAVA_HOME/bin/java" -ea -cp "$classes" WorkerHandoff
sh research/validation/verifier.sh
