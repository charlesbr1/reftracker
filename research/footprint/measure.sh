#!/bin/sh
set -eu

if [ "$#" -ne 2 ]; then
    echo 'Usage: sh research/footprint/measure.sh REFTRACKER_JAR BENCHMARK_DEPS' >&2
    exit 2
fi

jar=$1
deps=$2
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
probe="$root/research/footprint"
java=${JAVA_HOME:+"$JAVA_HOME/bin/"}java
javac=${JAVA_HOME:+"$JAVA_HOME/bin/"}javac
jar_tool=${JAVA_HOME:+"$JAVA_HOME/bin/"}jar
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

cp=$(PYTHONPATH="$root/benchmarks" python3 -B -c \
    'from pathlib import Path; from libraries import classpath; import sys; print(classpath(Path(sys.argv[1])))' "$deps")
mkdir "$tmp/classes"
"$javac" -proc:none --release 21 -cp "$jar:$cp" -d "$tmp/classes" \
    "$probe/RefTrackerFootprint.java" "$probe/TransportFootprint.java" \
    "$root/benchmarks/supplements/MinimalTransport.java"
"$jar_tool" cfm "$tmp/probe.jar" "$probe/reftracker-footprint.mf" -C "$tmp/classes" .

run_probe() {
    "$java" -Xms256m -Xmx256m -XX:+UseG1GC \
        --add-opens java.base/java.util.concurrent=ALL-UNNAMED \
        --add-opens java.base/java.util.concurrent.locks=ALL-UNNAMED \
        "-javaagent:$tmp/probe.jar" -cp "$tmp/probe.jar:$jar:$cp" "$@"
}

echo '# RefTracker layout with JVM defaults'
run_probe RefTrackerFootprint
if "$java" -XX:-UseCompactObjectHeaders -version >/dev/null 2>&1; then
    echo '# RefTracker layout without compact object headers'
    run_probe -XX:-UseCompactObjectHeaders RefTrackerFootprint
fi
echo '# Empty transport layout with JVM defaults'
run_probe TransportFootprint 'bench.MinimalTransport$SpscArray' 'bench.MinimalTransport$SpscLocal'
