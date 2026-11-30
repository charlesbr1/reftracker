"""Sweep the local SPSC transport depth with a fixed pool and reader topology."""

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


FIXTURE = supplements.BENCHMARKS / 'spsc-capacity' / 'SpscCapacity.java'
SOURCE = supplements.SOURCE
CAPACITIES = (1, 2, 4, 8, 16, 64)
PAYLOADS = (64, 4096)


def cases_for(payloads):
    return tuple(supplements.Case(f'spsc-capacity-{capacity}-{size}', 'bench.SpscCapacity.handoff', 1,
                                  {'capacity': str(capacity), 'bytes': str(size)})
                 for capacity, size in product(CAPACITIES, payloads))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'spsc-capacity-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--payloads', nargs='+', type=int, choices=PAYLOADS, default=(64,))
    parser.add_argument('--list', action='store_true', help='List the matrix without running Java')
    args = parser.parse_args()
    if len(args.payloads) != len(set(args.payloads)):
        parser.error('--payloads must not contain duplicates')
    cases = cases_for(sorted(args.payloads))
    if args.list:
        print(f'{len(cases)} cases × {len(supplements.ROUNDS)} JVMs')
        for case in cases:
            print(case.name)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    with (output / '.spsc-capacity.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another SPSC capacity campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
                      'common_runner_sha256': digest(Path(supplements.__file__)),
                      'stock_instances': 128, 'window': 128, 'first_message_wrap_distance': 64,
                      'relay_threads': 1, 'async_reader_threads': 1, 'reader_cpu_tokens': 256}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))

        # Use the existing supplemental fork protocol with this process-local matrix.
        supplements.GROUPS = {'throughput': cases}
        supplements.run_group('throughput', jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
