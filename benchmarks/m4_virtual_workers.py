"""Compare blocking platform and virtual RefTracker workers with a fixed stock."""

import argparse
import csv
import fcntl
from itertools import product
import os
from pathlib import Path
from statistics import median
import subprocess
import tempfile

from libraries import dependencies
from m4_campaign import command_output, digest, machine
import m4_supplements as supplements


FIXTURE = supplements.BENCHMARKS / 'virtual-workers' / 'VirtualWorkerFanout.java'
SOURCE = supplements.SOURCE
ROUNDS = (1, 2, 3)
STOCK = 64
DIAGNOSTIC_STOCK = 4096
MAILBOX = 65
WORKER_COUNTS = {'platform': (1, 16, 64, 256), 'virtual': (1, 16, 64, 256, 1024, 4096)}


def case(kind, workers, workload, fanout, stock=STOCK):
    name = f'virtual-workers-{kind}-{workers}-{workload}-to{fanout}-stock{stock}'
    return supplements.Case(name, 'bench.VirtualWorkerFanout.publish', 1,
                            {'kind': kind, 'workers': str(workers), 'workload': workload,
                             'fanout': str(fanout), 'stockSize': str(stock)})


def cases():
    for kind, counts in WORKER_COUNTS.items():
        for workers, workload in product(counts, ('checksum', 'sleep1ms')):
            yield case(kind, workers, workload, 1)
        for workers in counts:
            if workers in (16, 256, 4096):
                yield case(kind, workers, 'checksum', 4)
    for kind, workers in (('platform', 256), ('virtual', 256), ('virtual', 1024), ('virtual', 4096)):
        yield case(kind, workers, 'sleep1ms', 1, DIAGNOSTIC_STOCK)


CASES = tuple(cases())


def write_summary(output):
    temporary = output / 'summary.csv.tmp'
    with temporary.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('kind', 'workers', 'workload', 'recipients_per_instance', 'max_instances_in_flight',
                         'max_worker_tasks_in_flight', 'forks', 'median_instances_per_s', 'min_instances_per_s',
                         'max_instances_per_s', 'median_worker_tasks_per_s', 'median_alloc_bytes_per_instance',
                         'median_alloc_bytes_per_worker_task'))
        for workload_case in CASES:
            rates = []
            allocations = []
            for round_no in ROUNDS:
                path = output / f'{round_no}-{workload_case.name}-baseline.json'
                record, rate = supplements.read_result(path, workload_case)
                rates.append(rate)
                allocations.append(record['secondaryMetrics']['gc.alloc.rate.norm']['score'])
            params = workload_case.parameters
            fanout = int(params['fanout'])
            stock = int(params['stockSize'])
            writer.writerow((params['kind'], params['workers'], params['workload'], fanout, stock,
                             stock * fanout, len(rates), median(rates), min(rates), max(rates),
                             median(rates) * fanout, median(allocations), median(allocations) / fanout))
    temporary.replace(output / 'summary.csv')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'virtual-workers-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--list', action='store_true', help='List the matrix without starting Java')
    args = parser.parse_args()
    if args.list:
        print(f'{len(CASES)} cases × {len(ROUNDS)} independent JVMs')
        for workload_case in CASES:
            print(workload_case.name)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    with (output / '.virtual-workers.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another virtual workers campaign is using this result root')
        deps = dependencies(args.deps.resolve())
        provenance = {
            'git_revision': command_output('git', 'rev-parse', 'HEAD'),
            'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
            'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
            'runner_sha256': digest(Path(__file__)), 'common_runner_sha256': digest(Path(supplements.__file__)),
            'stock_instances': [STOCK, DIAGNOSTIC_STOCK], 'payload_bytes': 64, 'producer_threads': 1,
            'worker_mailbox_capacity': MAILBOX, 'blocking_workload_sleep_ms': 1,
            'producer_unit': 'published instance', 'worker_unit': 'one recipient checking one instance',
            'allocation_scope': 'JMH GC profiler, VM-wide bytes during the measurement intervals',
        }
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))
        supplements.GROUPS = {'throughput': CASES}
        supplements.ROUNDS = ROUNDS
        supplements.run_group('throughput', jdk, cp, output, provenance)
        write_summary(output / 'throughput')


if __name__ == '__main__':
    main()
