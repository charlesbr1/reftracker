"""Compare per-message and per-group rights against fixed-reader Disruptor gating."""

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


FIXTURE = supplements.BENCHMARKS / 'batch-ownership' / 'BatchOwnership.java'
SOURCE = supplements.SOURCE
GROUP_SIZES = (1, 4, 16)
MODES = ('native', 'perMessage', 'perGroup')
CASES = tuple(supplements.Case(f'batch-ownership-{size}-{mode}', 'bench.BatchOwnership.publish',
                               1, {'groupSize': str(size), 'mode': mode})
              for size, mode in product(GROUP_SIZES, MODES))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'batch-ownership-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--list', action='store_true', help='List the matrix without running Java')
    args = parser.parse_args()
    if args.list:
        print(f'{len(GROUP_SIZES)} group sizes × {len(MODES)} modes × {len(supplements.ROUNDS)} JVMs')
        for case in CASES:
            print(case.name)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    with (output / '.batch-ownership.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another batch ownership campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
                      'common_runner_sha256': digest(Path(supplements.__file__)),
                      'ring_slots': 16, 'reader_threads': 3, 'payload_bytes_per_message': 64,
                      'logical_messages_per_invocation': 256}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))

        # Use the standard supplemental protocol with this process-local case matrix.
        supplements.GROUPS = {'throughput': CASES}
        supplements.run_group('throughput', jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
