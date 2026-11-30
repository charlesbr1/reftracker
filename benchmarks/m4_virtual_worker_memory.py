"""Compare parked platform and virtual-worker heap and RSS with the same fixed stock."""

import argparse
import csv
import fcntl
import json
import os
from pathlib import Path
import random
from statistics import median
import subprocess
import tempfile

from m4_campaign import command_output, digest, machine
from m4_worker_memory import ROOT, ROUNDS, SAMPLES, STOCK, VM_ARGS, delta, read_phase, save_json, validate


FIXTURE = ROOT / 'benchmarks/virtual-worker-memory/VirtualWorkerMemory.java'
SOURCE = ROOT / 'src/main/java/reftracker/RefTracker.java'
SEED = 47516
SHARED_COUNTS = (1, 16, 64, 256)
CASES = (('control', 0), *((kind, count) for count in SHARED_COUNTS for kind in ('platform', 'virtual')),
         ('virtual', 1024), ('virtual', 4096))


def plan():
    rng = random.Random(SEED)
    for round_no in ROUNDS:
        if round_no % 2:
            order = rng.sample(CASES, len(CASES))
        for kind, count in order if round_no % 2 else reversed(order):
            yield round_no, kind, count


def check(record, round_no, kind, count):
    validate(record, count)
    if record['round'] != round_no or record['kind'] != kind:
        raise ValueError('Incorrect worker kind or round')
    for phase in ('baseline', 'parked'):
        threads = record[phase]['jvm_platform_threads']
        if type(threads) is not int or threads <= 0:
            raise ValueError(f'Invalid JVM platform thread count during {phase}')
    return record


def probe(jdk, classes, output, round_no, kind, count):
    path = output / f'{round_no}-{kind}-{count}.json'
    if path.is_file():
        return check(json.loads(path.read_text(encoding='utf-8')), round_no, kind, count)
    log_path = path.with_suffix('.log')
    command = [jdk / 'java', *VM_ARGS, '-cp', classes, 'VirtualWorkerMemory', kind, str(count)]
    with log_path.open('a', encoding='utf-8') as log, subprocess.Popen(
            command, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as process:
        try:
            record = {'round': round_no, 'kind': kind, 'workers': count, **STOCK}
            record['baseline'] = read_phase(process, 'baseline', 0, log)
            process.stdin.write('start\n')
            process.stdin.flush()
            record['parked'] = read_phase(process, 'parked', count, log)
            process.stdin.write('stop\n')
            process.stdin.flush()
            if process.wait(timeout=15):
                raise RuntimeError('JVM failed its teardown')
            record['live_heap_delta_bytes'] = delta(record, 'live_heap_samples_bytes')
            record['rss_delta_kib'] = delta(record, 'rss_samples_kib')
            check(record, round_no, kind, count)
        except (KeyError, ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
            raise RuntimeError(f'{kind} {count}, round {round_no}: see {log_path}: {error}') from error
        finally:
            if process.poll() is None:
                process.kill()
    save_json(path, record)
    return record


def write_summary(output, results):
    target = output / 'summary.csv'
    temporary = target.with_suffix('.csv.tmp')
    with temporary.open('w', newline='', encoding='utf-8') as stream:
        writer = csv.writer(stream)
        writer.writerow(('kind', 'workers', 'forks', *STOCK,
                         'thread_stack_size_kib', 'thread_stack_size_origin',
                         'baseline_live_heap_bytes', 'parked_live_heap_bytes', 'delta_live_heap_bytes',
                         'min_delta_live_heap_bytes', 'max_delta_live_heap_bytes',
                         'baseline_rss_kib', 'parked_rss_kib', 'delta_rss_kib',
                         'min_delta_rss_kib', 'max_delta_rss_kib',
                         'baseline_jvm_platform_threads', 'parked_jvm_platform_threads'))
        for (kind, count), records in results.items():
            stack, = {(r['baseline']['thread_stack_size_kib'], r['baseline']['thread_stack_size_origin']) for r in records}
            row = [kind, count, len(records), *STOCK.values(), *stack]
            for key, change in (('live_heap_samples_bytes', 'live_heap_delta_bytes'), ('rss_samples_kib', 'rss_delta_kib')):
                row.extend(median(median(r[phase][key]) for r in records) for phase in ('baseline', 'parked'))
                differences = [r[change] for r in records]
                row.extend((median(differences), min(differences), max(differences)))
            row.extend(median(r[phase]['jvm_platform_threads'] for r in records) for phase in ('baseline', 'parked'))
            writer.writerow(row)
    temporary.replace(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT.parent / 'virtual-worker-memory-results')
    parser.add_argument('--list', action='store_true', help='Show the matrix without running Java')
    args = parser.parse_args()
    if args.list:
        print(f'{len(CASES)} cases × {len(ROUNDS)} JVMs, {SAMPLES} samples per phase')
        for kind, count in CASES:
            print(kind, count)
        return
    if not os.environ.get('JAVA_HOME'):
        parser.error('Set JAVA_HOME to a full JDK 21 or newer')
    jdk = Path(os.environ['JAVA_HOME']).resolve() / 'bin'
    output = args.out.resolve()
    output.mkdir(parents=True, exist_ok=True)
    lock_path = output / '.virtual-worker-memory.lock'
    with lock_path.open('a') as lock, tempfile.TemporaryDirectory() as classes:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('Another worker memory sweep is using this result directory')
        configuration = {
            'provenance': {'source_sha256': digest(SOURCE), 'fixture_sha256': digest(FIXTURE),
                           'driver_sha256': digest(Path(__file__)),
                           'probe_helpers_sha256': digest(ROOT / 'benchmarks/m4_worker_memory.py'),
                           'machine': machine(), 'java_version': command_output(jdk / 'java', '--version')},
            'cases': [{'kind': kind, 'workers': count} for kind, count in CASES],
            'rounds': list(ROUNDS), 'seed': SEED, 'samples_per_phase': SAMPLES,
            'jvm_args': list(VM_ARGS), 'stock': STOCK,
        }
        manifest_path = output / 'manifest.json'
        state = {'configuration': configuration}
        if manifest_path.is_file():
            state = json.loads(manifest_path.read_text(encoding='utf-8'))
            if state['configuration'] != configuration:
                parser.error('Probe input or protocol changed; choose another --out')
            if state.get('complete'):
                expected = {f'{round_no}-{kind}-{count}.json' for round_no, kind, count in plan()} | {'summary.csv'}
                recorded = state['files']
                if recorded.keys() != expected or any(not (output / name).is_file()
                                                      or digest(output / name) != sha for name, sha in recorded.items()):
                    parser.error('Completed probe artifacts differ from their recorded digests')
                print(f'{len(CASES) * len(ROUNDS)} finished JVM observations verified')
                return
        else:
            if any(path != lock_path for path in output.iterdir()):
                parser.error('Use a fresh result directory')
            save_json(manifest_path, state)

        subprocess.run([jdk / 'javac', '--release', '21', '-d', classes, SOURCE, FIXTURE], check=True)
        results = {case: [] for case in CASES}
        raw = []
        for round_no, kind, count in plan():
            record = probe(jdk, classes, output, round_no, kind, count)
            results[kind, count].append(record)
            raw.append(output / f'{round_no}-{kind}-{count}.json')
            print(round_no, kind, count, record['live_heap_delta_bytes'], record['rss_delta_kib'], flush=True)
        write_summary(output, results)
        state['files'] = {path.name: digest(path) for path in sorted((*raw, output / 'summary.csv'))}
        state['complete'] = True
        save_json(manifest_path, state)


if __name__ == '__main__':
    main()
