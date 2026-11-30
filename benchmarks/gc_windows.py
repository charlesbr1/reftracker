"""Run paired heap-pressure trials, saving each completed window and its GC pause overlap."""
import argparse
import csv
import gzip
import math
import os
from pathlib import Path
import subprocess
import tempfile

from libraries import classpath

ROOT = Path(__file__).resolve().parents[1]
CASES = ((1024, 64), (524288, 64), (1024, 256), (524288, 256))
MODES = ('tracked', 'gc')


def percentile(samples, fraction):
    return sorted(samples)[math.ceil(len(samples) * fraction) - 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--deps', type=Path, default=ROOT / 'build/deps')
    args = parser.parse_args()
    cp = classpath(args.deps)
    jdk = Path(os.environ['JAVA_HOME']) / 'bin'
    args.out.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory() as tmp, (args.out / 'forks.csv').open('w') as summary, \
            gzip.open(args.out / 'windows.csv.gz', 'wt') as detail:
        build = Path(tmp)
        subprocess.run([jdk/'javac', '--release', '21', '-proc:none', '-cp', cp, '-d', build,
                        ROOT/'src/main/java/reftracker/RefTracker.java', ROOT/'benchmarks/SlowHandoff.java',
                        ROOT/'benchmarks/GcWindows.java'], check=True)
        cp = tmp + os.pathsep + cp
        jfr = build / 'run.jfr'
        writer = csv.writer(summary, lineterminator='\n')
        raw = csv.writer(detail, lineterminator='\n')
        keys = ('round', 'bytes', 'heap_mib', 'mode')
        raw.writerow((*keys, 'start_offset_ns', 'duration_ns', 'gc_pause_overlap_ns'))
        writer.writerow((*keys, 'windows', 'messages_per_s', 'p50_ns', 'p99_ns', 'paused_windows',
                         'pause_overlap_ns', 'elapsed_ns', 'paused_p50_ns', 'unpaused_p50_ns'))
        for rnd in range(4):
            cases = CASES[rnd:] + CASES[:rnd]
            for size, heap in cases:
                count = 32768 if size == 1024 else 2048
                for mode in (MODES if rnd % 2 == 0 else MODES[::-1]):
                    key = (rnd + 1, size, heap, mode)
                    subprocess.run([jdk/'java', f'-Xms{heap}m', f'-Xmx{heap}m', '-XX:+UseG1GC',
                                    '-cp', cp, 'bench.GcWindows', mode, str(size), str(count), jfr],
                                   check=True, timeout=120)
                    text = subprocess.check_output([jdk/'java', '-cp', cp, 'bench.GcWindows',
                                                    'read', jfr, str(count)], text=True, timeout=60)
                    windows = [tuple(map(int, line.split(','))) for line in text.splitlines()]
                    assert len(windows) == count and all(0 <= pause <= duration for _, duration, pause in windows)
                    raw.writerows((*key, *row) for row in windows)
                    elapsed = sum(windows[-1][:2])
                    durations = [duration for _, duration, _ in windows]
                    paused = [d for _, d, pause in windows if pause]
                    clear = [d for _, d, pause in windows if not pause]
                    writer.writerow((*key, count, count * 16e9 / elapsed, percentile(durations, .50),
                                     percentile(durations, .99), len(paused), sum(r[2] for r in windows),
                                     elapsed, percentile(paused, .50) if paused else '', percentile(clear, .50) if clear else ''))
                    summary.flush()
                    print(*key, flush=True)


if __name__ == '__main__':
    main()
