"""Compare three ownership strategies while formatting and reading NDJSON telemetry."""

import argparse
import fcntl
from itertools import product
import os
from pathlib import Path
import subprocess
import tempfile

from libraries import classpath
from m4_campaign import command_output, digest, machine
import m4_supplements as supplements


FIXTURE = supplements.BENCHMARKS / 'telemetry-text' / 'TelemetryFanout.java'
SOURCE = supplements.SOURCE
HEAP_ARGS = ('-Xms128m', '-Xmx128m', '-XX:+UseG1GC')
SIZES = (4096, 16384, 65536, 262144)
MODES = ('pooledBuilder', 'scratchString', 'slotBuilder')
CASES = tuple(supplements.Case(f'telemetry-{size}-{mode}', 'bench.TelemetryFanout.fanout',
                               1, {'payloadBytes': str(size), 'mode': mode})
              for size, mode in product(SIZES, MODES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'text-telemetry-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--list', action='store_true', help='List the matrix without running Java')
    args = parser.parse_args()
    if args.list:
        print(f'{len(SIZES)} payloads × {len(MODES)} modes × {len(supplements.ROUNDS)} JVMs')
        for case in CASES:
            print(case.name)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    with (output / '.text-telemetry.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another text telemetry campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
                      'common_runner_sha256': digest(Path(supplements.__file__)),
                      'window': 16, 'reader_threads': 2, 'ndjson_row_bytes': 64}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))

        # This process uses the existing fork protocol and the published text heap size.
        supplements.HEAP_ARGS = HEAP_ARGS
        supplements.GROUPS = {'throughput': CASES}
        supplements.run_group('throughput', jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
