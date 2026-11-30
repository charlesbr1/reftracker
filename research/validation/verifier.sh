#!/bin/sh
set -eu
cd "$(dirname "$0")"
: "${JAVA_HOME:?Set JAVA_HOME to a full JDK 21 or newer}"
classes=$(mktemp -d)
trap 'rm -rf "$classes"' EXIT
src=../../src/main/java/reftracker/RefTracker.java
j="$JAVA_HOME/bin/java"
"$j" --version
shasum -a 256 "$src"
"$JAVA_HOME/bin/javac" --release 21 -Xlint:all -Werror --add-modules jdk.jdi -g -d "$classes" "$src" ./*.java
"$j" -ea -cp "$classes" reftracker.VerifierDirect
"$j" -ea -cp "$classes" reftracker.NumericCheckout
"$j" -ea -cp "$classes" reftracker.VerifierKeyless
python3 bytecode.py "$classes"
for scenario in single credit close tickets dispatch old-key next-key borrow-shared borrow-publish; do
    "$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.ExceptionalPins "$scenario"
done
for scenario in aba mark; do
    "$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.RestitutionSuspendue "$src" "$scenario"
done
"$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.VerificationPauses "$src"
"$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.BulkSuspendu "$src"
"$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.GateSuspendu "$src"
"$j" -ea --add-modules jdk.jdi -cp "$classes" reftracker.RearmementSuspendu "$src"
"$j" -Xint -XX:-UseTLAB -XX:+UseSerialGC -Xms24m -Xmx24m -ea -cp "$classes" reftracker.StandbyOome
# Warm the optimizing compiler synchronously before the allocation sample.
"$j" -ea -Xbatch -XX:-TieredCompilation -XX:CompileThreshold=1000 -XX:-DoEscapeAnalysis -cp "$classes" reftracker.AllocDirect
