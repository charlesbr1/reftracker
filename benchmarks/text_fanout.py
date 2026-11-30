"""Measure formatting and two-reader handoff with five text ownership strategies."""
import argparse
import csv
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
from libraries import classpath

ROOT = Path(__file__).resolve().parents[1]
MODES = ('pooledBuilder', 'scratchString', 'concat', 'freshBuilder', 'slotBuilder')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--deps', type=Path, default=ROOT/'build/deps')
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']) / 'bin'
    deps = classpath(args.deps)
    with tempfile.TemporaryDirectory() as tmp, args.out.open('x') as file:
        build = Path(tmp)
        subprocess.run([jdk/'javac', '--release', '21', '-proc:full', '-cp', deps,
                        '-processorpath', deps, '-d', build, ROOT/'benchmarks/TextFanout.java',
                        ROOT/'src/main/java/reftracker/RefTracker.java'], check=True)
        cp = tmp + os.pathsep + deps
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(('round', 'body_chars', 'mode', 'messages_per_s', 'bytes_per_message', 'collections', 'gc_ms'))
        cases = [(size, mode) for size in (32, 1024, 16384) for mode in MODES]
        random.Random(39).shuffle(cases)
        for rnd in range(1, 5):
            for size, mode in (cases if rnd % 2 else reversed(cases)):
                report = build/'result.json'
                subprocess.run([jdk/'java', '-cp', cp, 'org.openjdk.jmh.Main', 'bench.TextFanout.fanout',
                                '-p', 'bodyChars='+str(size), '-p', 'mode='+mode,
                                '-t', '1', '-f', '1', '-wi', '3', '-w', '250ms', '-i', '4', '-r', '300ms',
                                '-jvmArgs', '-Xms128m -Xmx128m -XX:+UseG1GC', '-foe', 'true',
                                '-prof', 'gc', '-rf', 'json', '-rff', report], check=True, timeout=75)
                row, = json.loads(report.read_text())
                m = row['secondaryMetrics']
                writer.writerow((rnd, size, mode, row['primaryMetric']['score'], m['gc.alloc.rate.norm']['score'],
                                 m['gc.count']['score'], m['gc.time']['score'] if 'gc.time' in m else 0))
                file.flush()


if __name__ == '__main__':
    main()
