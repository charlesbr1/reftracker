"""Reproduce large RefTracker stock throughput and live heap measurements."""

import argparse
import csv
import fcntl
from itertools import product
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile

from libraries import classpath
from m4_campaign import command_output, digest, machine, save_json, utc
import m4_supplements as supplements


FIXTURE = supplements.BENCHMARKS / 'large-stock' / 'LargeStockPool.java'
SOURCE = supplements.SOURCE
STORAGE = 'ArrayBlockingQueue'
STOCKS = ((16, 1_000_000), (64, 64), (64, 4_096), (64, 65_536), (64, 1_000_000),
          (4_096, 16_384), (65_536, 1_024), (1_048_576, 32))
PRODUCERS = (1, 9, 64)
HEAP_ARGS = ('-Xms512m', '-Xmx512m', '-XX:+UseG1GC')
PROBE_ARGS = (*HEAP_ARGS, '-XX:-ExplicitGCInvokesConcurrent', '-XX:-DisableExplicitGC')
PROBE_SAMPLES = 5
GROUPS = ('heap', 'throughput')
THROUGHPUT_CASES = tuple(supplements.Case(f'large-stock-{size}-{instances}-{producers}',
                                          'bench.LargeStockPool.checkout', producers,
                                          {'bytes': str(size), 'instances': str(instances)})
                         for (size, instances), producers in product(STOCKS, PRODUCERS))


def heap_plan():
    rng = random.Random(supplements.SEED)
    for round_no in supplements.ROUNDS:
        if round_no % 2:
            order = rng.sample(STOCKS, len(STOCKS))
        for size, instances in order if round_no % 2 else reversed(order):
            yield round_no, size, instances


def validate_heap(record, size, instances):
    if (record['payload_bytes'], record['instances'], record['storage']) != (size, instances, STORAGE):
        raise ValueError('Wrong stock geometry or storage in heap result')
    maximum = record['heap_max_bytes']
    for name, result in (('baseline_samples_bytes', 'heap_used_baseline_bytes'),
                         ('stock_samples_bytes', 'heap_used_stock_bytes')):
        samples = record[name]
        if (len(samples) != PROBE_SAMPLES or any(type(value) is not int or not 0 < value <= maximum
                                                 for value in samples)
                or record[result] != median(samples)):
            raise ValueError(f'Invalid heap samples: {name}')
    if record['live_heap_delta_bytes'] != record['heap_used_stock_bytes'] - record['heap_used_baseline_bytes']:
        raise ValueError('Invalid live heap delta')
    return record


def run_heap_trial(jdk, cp, out, round_no, size, instances):
    raw = out / f'{round_no}-large-stock-{size}-{instances}.json'
    if raw.is_file():
        return validate_heap(json.loads(raw.read_text(encoding='utf-8')), size, instances)
    command = [jdk / 'java', *PROBE_ARGS, '-cp', cp, 'bench.LargeStockPool', str(size), str(instances)]
    log = raw.with_suffix('.log')
    with log.open('a', encoding='utf-8') as stream:
        print(f'\n--- {utc()} ---', file=stream, flush=True)
        try:
            run = subprocess.run(command, stdout=subprocess.PIPE, stderr=stream, text=True, timeout=75)
            stream.write(run.stdout)
            run.check_returncode()
            record = validate_heap(json.loads(run.stdout), size, instances)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, ValueError, KeyError) as error:
            raise RuntimeError(f'Heap probe failed; see {log}') from error
    save_json(raw, record)
    return record


def write_heap_summary(output, results):
    temporary = output / 'summary.csv.tmp'
    with temporary.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(('payload_bytes', 'instances', 'storage', 'forks', 'median_baseline_used_bytes',
                         'median_stock_used_bytes', 'median_live_heap_delta_bytes',
                         'min_live_heap_delta_bytes', 'max_live_heap_delta_bytes', 'median_max_heap_bytes'))
        for (size, instances), records in results.items():
            deltas = [record['live_heap_delta_bytes'] for record in records]
            writer.writerow((size, instances, STORAGE, len(records),
                             median(record['heap_used_baseline_bytes'] for record in records),
                             median(record['heap_used_stock_bytes'] for record in records),
                             median(deltas), min(deltas), max(deltas),
                             median(record['heap_max_bytes'] for record in records)))
    temporary.replace(output / 'summary.csv')


def run_heap(jdk, cp, base, provenance):
    output = base / 'heap'
    output.mkdir(exist_ok=True)
    manifest = output / 'manifest.json'
    config = {'provenance': provenance, 'stocks': [list(stock) for stock in STOCKS],
              'storage': STORAGE, 'samples_each': PROBE_SAMPLES, 'jvm_args': list(PROBE_ARGS),
              'rounds': list(supplements.ROUNDS), 'seed': supplements.SEED}
    if manifest.is_file():
        state = json.loads(manifest.read_text(encoding='utf-8'))
        if state['configuration'] != config:
            raise ValueError(f'{output}: benchmark input or protocol changed; choose another --out')
    else:
        if any(output.iterdir()):
            raise ValueError(f'{output}: use a fresh result directory')
        state = {'configuration': config, 'started_utc': utc()}
        save_json(manifest, state)

    results = {stock: [] for stock in STOCKS}
    for round_no, size, instances in heap_plan():
        result = run_heap_trial(jdk, cp, output, round_no, size, instances)
        results[size, instances].append(result)
        print('heap', round_no, size, instances, result['live_heap_delta_bytes'], flush=True)
    write_heap_summary(output, results)
    state['completed_utc'] = utc()
    save_json(manifest, state)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=supplements.ROOT.parent / 'large-stock-results')
    parser.add_argument('--deps', type=Path, default=supplements.ROOT / 'build/deps')
    parser.add_argument('--groups', nargs='+', choices=GROUPS, default=GROUPS)
    parser.add_argument('--list', action='store_true', help='List the matrix without running Java')
    args = parser.parse_args()
    if len(args.groups) != len(set(args.groups)):
        parser.error('--groups must not contain duplicates')
    if args.list:
        print('Payload bytes × instances:', ', '.join(f'{size}×{instances}' for size, instances in STOCKS))
        print('Producer threads:', ', '.join(map(str, PRODUCERS)))
        for group in args.groups:
            size = len(STOCKS) if group == 'heap' else len(THROUGHPUT_CASES)
            print(f'{group}: {size} cases × {len(supplements.ROUNDS)} JVMs')
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME')

    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    common_runner = Path(supplements.__file__)
    with (output / '.large-stock.lock').open('a') as lock, tempfile.TemporaryDirectory() as work:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another large-stock campaign is using this result root')
        deps = classpath(args.deps)
        provenance = {'git_revision': command_output('git', 'rev-parse', 'HEAD'),
                      'java_version': command_output(jdk / 'java', '--version'), 'machine': machine(),
                      'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
                      'common_runner_sha256': digest(common_runner), 'storage': STORAGE}
        subprocess.run([jdk / 'javac', '--release', '21', '-proc:full', '-cp', deps, '-processorpath', deps,
                        '-d', work, SOURCE, FIXTURE], check=True)
        cp = os.pathsep.join((work, deps))

        # In this process only, reuse the supplemental JMH launcher with the
        # larger fixed heap and the large-stock case matrix.
        supplements.HEAP_ARGS = HEAP_ARGS
        supplements.GROUPS = {'throughput': THROUGHPUT_CASES}
        for group in args.groups:
            if group == 'heap':
                run_heap(jdk, cp, output, provenance)
            else:
                supplements.run_group(group, jdk, cp, output, provenance)


if __name__ == '__main__':
    main()
