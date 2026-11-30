"""Compare recycling with fresh frames under requested and allocation-driven Full GC."""
import argparse
import csv
import gzip
from itertools import permutations
import os
from pathlib import Path
import re
import subprocess
import tempfile

from libraries import classpath

ROOT = Path(__file__).resolve().parents[1]
# Collector, fixed heap (MiB), number of drained batches between explicit requests.
CASES = (('G1', 64, 128), ('G1', 64, 0), ('G1', 32, 0), ('Serial', 32, 0))
WARMUP = 512
BATCHES = 2048
PAUSE = re.compile(r'^\[(\d+)ms\].*GC\(\d+\) Pause (\w+) .* ([\d.]+)ms$')


def trial(jdk, classes, deps, out, rnd, collector, heap, interval, mode):
    stem = f'{rnd}-{collector}-{heap}-{interval}-{mode}'
    log = classes/'gc.log'
    command = [jdk/'java', f'-Xms{heap}m', f'-Xmx{heap}m', f'-XX:+Use{collector}GC',
               '-XX:-ExplicitGCInvokesConcurrent', '-XX:+ExitOnOutOfMemoryError',
               f'-Xlog:gc=info:file={log}:uptimemillis,level,tags:filecount=0',
               '-cp', str(classes) + os.pathsep + deps, 'bench.FullGc', mode,
               str(WARMUP), str(BATCHES), str(interval)]
    print(stem, flush=True)
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    if result.returncode:
        raise RuntimeError(f'{stem} failed ({result.returncode}): {result.stdout}\n{result.stderr}')
    start, end, elapsed, frames = map(int, result.stdout.strip().split(','))
    if elapsed <= 0 or frames != 16 * BATCHES:
        raise ValueError(f'Incomplete measurement: {result.stdout}')
    content = log.read_text()
    log.unlink()
    with gzip.open(out/f'{stem}.log.gz', 'wt') as archive:
        archive.write(content)
    pauses, full = [], []
    requested = 0
    for line in content.splitlines():
        if ' Pause ' not in line:
            continue
        match = PAUSE.match(line)
        if not match:
            raise ValueError(f'Unrecognized GC pause: {line}')
        stamp, kind, duration = match.groups()
        if start < int(stamp) <= end:
            pauses.append(float(duration))
            if kind == 'Full':
                full.append(float(duration))
                requested += 'System.gc()' in line
    expected = BATCHES // interval if interval else 0
    if requested != expected:
        raise ValueError(f'{stem}: observed {requested} of {expected} requested Full GCs')
    return (rnd, collector, heap, interval, mode, start, end, elapsed, frames, len(pauses),
            len(full), requested, round(sum(pauses), 6), round(sum(full), 6), max(full, default=0))


def schedule(pool_control):
    if pool_control:
        for rnd, modes in enumerate(permutations(('tracked', 'netty', 'gc')), 1):
            for mode in modes:
                yield rnd, 'Serial', 32, 0, mode
        return
    for i in range(4):
        for collector, heap, interval in CASES[i:] + CASES[:i]:
            modes = ('tracked', 'gc') if i % 2 == 0 else ('gc', 'tracked')
            for mode in modes:
                yield i + 1, collector, heap, interval, mode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deps', type=Path, default=ROOT/'build/deps')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--pool-control', action='store_true',
                        help='Compare RefTracker, Netty and fresh frames under automatic Serial GC at 32 MiB.')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    jdk = Path(os.environ['JAVA_HOME'])/'bin'
    deps = classpath(args.deps)
    with tempfile.TemporaryDirectory() as tmp, (args.out/'trials.csv').open('w') as file:
        classes = Path(tmp)
        subprocess.run([jdk/'javac', '--release', '21', '-proc:none', '-cp', deps, '-d', classes,
                        ROOT/'src/main/java/reftracker/RefTracker.java',
                        ROOT/'benchmarks/SlowHandoff.java', ROOT/'benchmarks/FullGc.java'], check=True)
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(('round', 'collector', 'heap_mib', 'request_every_batches', 'mode',
                         'start_ms', 'end_ms', 'elapsed_ns', 'frames', 'pauses', 'full_pauses',
                         'requested_full_pauses', 'pause_ms', 'full_ms', 'max_full_ms'))
        for case in schedule(args.pool_control):
            writer.writerow(trial(jdk, classes, deps, args.out, *case))
            file.flush()


if __name__ == '__main__':
    main()
