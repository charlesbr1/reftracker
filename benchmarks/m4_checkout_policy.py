"""Compare the three PoolCheckout policies with their direct queue equivalents."""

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


FIXTURE = supplements.BENCHMARKS / 'checkout-policy' / 'PoolCheckoutPolicy.java'
SOURCE = supplements.SOURCE
POLICY_SOURCE = SOURCE.with_name('PoolCheckout.java')
OPERATIONS = (('takeOrWait', 'available'), ('takeOrThrow', 'available'),
              ('takeOrAllocate', 'available'), ('takeOrAllocate', 'empty'))
CASES = tuple(supplements.Case(f'checkout-policy-{operation}-{implementation}-{stock}-{producers}',
                               f'bench.PoolCheckoutPolicy.{implementation}{operation[0].upper()}{operation[1:]}',
                               producers, {'stock': stock})
              for (operation, stock), implementation, producers in product(OPERATIONS, ('manual', 'helper'), (1, 3)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'checkout-policy-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--list', action='store_true', help='List the matrix without running Java')
    args = parser.parse_args()
    if args.list:
        print(f'{len(CASES)} cases × {len(supplements.ROUNDS)} JVMs')
        for case in CASES:
            print(case.name)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')
    if not POLICY_SOURCE.is_file():
        parser.error(f'Missing public helper source: {POLICY_SOURCE}')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    common_runner = Path(supplements.__file__)
    with (output / '.checkout-policy.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another checkout-policy campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE), 'checkout_policy_sha256': digest(POLICY_SOURCE),
                      'fixture_sha256': digest(FIXTURE), 'common_runner_sha256': digest(common_runner),
                      'storage': 'ArrayBlockingQueue', 'stock_capacity': 16, 'payload_bytes': 64}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, POLICY_SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))

        # The shared runner uses this process-local matrix and its standard G1 settings.
        supplements.GROUPS = {'throughput': CASES}
        supplements.run_group('throughput', jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
