"""Compare checkout-key representations on the same protocol. Requires JAVA_HOME."""
import argparse
import csv
import json
import os
import random
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'research/bench'))
from mesurer import dependencies


def replace(source, before, after, count):
    if source.count(before) != count:
        raise ValueError(f'Review benchmark substitution: {before}')
    return source.replace(before, after)


def boxed_baseline():
    source = (ROOT / 'research/source/RefTracker.java').read_text()
    source = replace(source, 'volatile String id;', 'volatile Long id;', 1)
    source = replace(source, 'String expectedId', 'Long expectedId', 4)
    return 'package boxed;\n' + source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deps', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    cp = dependencies(args.deps.resolve())
    jdk = Path(os.environ['JAVA_HOME']) / 'bin'
    original = ROOT / 'src/main/java/reftracker/RefTracker.java'
    cases = [(t, m) for t in (1, 3) for m in
             ('sameString', 'equalString', 'decimalString', 'primitiveLong', 'boxedLong')]
    random.Random(42).shuffle(cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, args.out.open('x') as results:
        build = Path(tmp)
        sources = [original, HERE / 'CheckoutIds.java']
        dest = build / 'boxed' / 'RefTracker.java'
        dest.parent.mkdir()
        dest.write_text(boxed_baseline())
        sources.append(dest)
        subprocess.run([jdk / 'javac', '--release', '21', '-cp', cp, '-processorpath', cp,
                        '-d', build, *sources], check=True)
        writer = csv.writer(results, lineterminator="\n")
        writer.writerow(['round', 'threads', 'mode', 'operations_per_second', 'bytes_per_operation'])
        for rnd in range(1, 5):
            for threads, mode in (cases if rnd % 2 else reversed(cases)):
                report = build / 'result.json'
                subprocess.run([jdk / 'java', '-cp', str(build) + os.pathsep + cp,
                                'org.openjdk.jmh.Main', 'CheckoutIds[.]' + mode + '$',
                                '-t', str(threads), '-f', '1', '-wi', '3', '-w', '250ms',
                                '-i', '4', '-r', '300ms', '-jvmArgs', '-Xms128m -Xmx128m -XX:+UseG1GC',
                                '-prof', 'gc', '-foe', 'true', '-rf', 'json', '-rff', report],
                               check=True)
                row, = json.loads(report.read_text())
                writer.writerow([rnd, threads, mode, row['primaryMetric']['score'],
                                 row['secondaryMetrics']['gc.alloc.rate.norm']['score']])
                results.flush()


if __name__ == '__main__':
    main()
