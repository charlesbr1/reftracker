"""Run two counterbalanced 60-second trials per strategy with G1 GC logging."""
import argparse
import csv
import gzip
import os
from pathlib import Path
import re
import subprocess
import tempfile
from libraries import classpath

ROOT = Path(__file__).resolve().parents[1]
CASES = (('frames', 'tracked', 64), ('frames', 'gc', 64),
         ('text', 'scratchString', 128), ('text', 'pooledBuilder', 128))
PAUSE = re.compile(r'^\[(\d+)ms\].*GC\(\d+\) Pause (\w+) .*?(\d+)M->(\d+)M\(\d+M\) ([\d.]+)ms$')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deps', type=Path, default=ROOT / 'build/deps')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    jdk = Path(os.environ['JAVA_HOME'])/'bin'
    deps = classpath(args.deps)
    with tempfile.TemporaryDirectory() as tmp, (args.out/'intervals.csv').open('w') as file:
        build = Path(tmp)
        sources = [ROOT/'benchmarks'/name for name in ('SustainedGc.java', 'SlowHandoff.java', 'TextFanout.java')]
        subprocess.run([jdk/'javac', '--release', '21', '-proc:none', '-cp', deps, '-d', build,
                        ROOT/'src/main/java/reftracker/RefTracker.java', *sources], check=True)
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(('round', 'case', 'mode', 'heap_mib', 'interval', 'start_ms', 'end_ms', 'elapsed_ns',
                         'messages', 'allocated_bytes', 'pauses', 'full_pauses', 'pause_ms', 'max_pause_ms',
                         'min_post_gc_mib', 'max_post_gc_mib'))
        for rnd, order in enumerate((CASES, reversed(CASES)), 1):
            for case, mode, heap in order:
                log = build/'gc.log'
                print('Starting', rnd, case, mode, flush=True)
                command = [jdk/'java', f'-Xms{heap}m', f'-Xmx{heap}m', '-XX:+UseG1GC',
                           f'-Xlog:gc=info:file={log}:uptimemillis,level,tags:filecount=0',
                           '-cp', tmp + os.pathsep + deps, 'bench.SustainedGc', mode]
                result = subprocess.run(command, capture_output=True, text=True, timeout=180)
                if result.returncode:
                    raise RuntimeError(f'{mode} failed in round {rnd}: {result.stderr[-4000:]}')
                content = log.read_text()
                pauses = []
                for line in content.splitlines():
                    if ' Pause ' in line:
                        match = PAUSE.match(line)
                        if not match:
                            raise ValueError(f'Unrecognized pause: {line}')
                        end, kind, _, after, duration = match.groups()
                        pauses.append((int(end), kind, int(after), float(duration)))
                with gzip.open(args.out/f'{rnd}-{mode}.log.gz', 'wt') as archive:
                    archive.write(content)
                samples = [[int(x) for x in line.split(',')] for line in result.stdout.splitlines()]
                assert [s[0] for s in samples] == list(range(1, 7))
                assert sum(s[3] for s in samples) >= 60_000_000_000
                assert all(a[2] == b[1] for a, b in zip(samples, samples[1:]))
                for period, start, end, elapsed, count, alloc in samples:
                    assert elapsed > 0 and count > 0 and count % 16 == 0 and alloc >= 0
                    observed = [p for p in pauses if start < p[0] <= end]
                    durations = [p[3] for p in observed]
                    occupancy = [p[2] for p in observed]
                    writer.writerow((rnd, case, mode, heap, period, start, end, elapsed, count, alloc,
                                     len(observed), sum(p[1]=='Full' for p in observed), round(sum(durations), 6),
                                     max(durations, default=0), min(occupancy, default=''), max(occupancy, default='')))
                file.flush()
                log.unlink()


if __name__ == '__main__':
    main()
