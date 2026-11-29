"""Benchmark asynchronous ownership on a four-slot ring with sixteen outstanding tasks."""
import argparse
import csv
import gzip
import json
import os
from pathlib import Path
import random
import statistics
import subprocess
import tempfile

from libraries import classpath

ROOT = Path(__file__).resolve().parents[1]
SIZES = (64, 256, 512, 1024, 4096, 16384, 32768, 65536, 131072, 262144, 524288, 1048576)
MODES = ('tracked', 'netty', 'copy', 'pooledCopy', 'gc')
VM = ('-Xms256m', '-Xmx256m', '-XX:+UseG1GC')


def memory(java, cp, size, mode):
    args = [java, *VM, '-cp', cp, 'bench.SlowHandoff', mode, str(size)]
    readings = {}
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as child:
        for phase in ('backlog', 'idle'):
            parts = child.stdout.readline().split()
            if len(parts) != 2 or parts[0] != phase:
                raise RuntimeError((phase, parts, child.poll()))
            rss = int(subprocess.check_output(['ps', '-o', 'rss=', '-p', str(child.pid)], text=True))
            readings[phase] = (int(parts[1]), rss)
            child.stdin.write('x')
            child.stdin.flush()
        if child.wait(timeout=20):
            raise RuntimeError("Memory integrity check failed")
    return readings


def throughput(java, cp, size, mode, result, log):
    args = [java, '-cp', cp, 'org.openjdk.jmh.Main', 'bench.SlowHandoff.handoff',
            '-p', 'bytes='+str(size), '-p', 'implementation='+mode, '-t', '1', '-f', '1',
            '-wi','3','-w','250ms','-i','4','-r','300ms','-jvmArgs',' '.join(VM),
            '-prof','gc','-foe','true','-rf','json','-rff',str(result)]
    with log.open('w') as out:
        status = subprocess.run(args, stdout=out, stderr=subprocess.STDOUT, timeout=75)
    if status.returncode:
        raise RuntimeError(log.read_text()[-5000:])
    data, = json.loads(result.read_text())
    assert data['params'] == {'bytes':str(size), 'implementation':mode}
    assert data['primaryMetric']['scoreUnit'] == 'ops/s'
    samples, = data['primaryMetric']['rawData']
    assert len(samples) == 4 and min(samples) > 0
    allocation = data['secondaryMetrics']['gc.alloc.rate.norm']
    assert allocation['scoreUnit'] == 'B/op'
    data['jvm'] = 'java'
    result.write_text(json.dumps([data],indent=2)+'\n')
    return statistics.mean(samples), allocation['score']


def archive_trials(source, target, sizes, rounds):
    """Preserve every JMH observation in one deterministic, newline-delimited archive."""
    with target.open('wb') as binary, gzip.GzipFile(fileobj=binary, mode='wb', filename='', mtime=0) as archive:
        for i in range(1,rounds+1):
            for size in sorted(sizes):
                for mode in MODES:
                    trial, = json.loads((source / f'{i}-{size}-{mode}.json').read_text())
                    record = {'round':i, 'jmh':trial}
                    archive.write((json.dumps(record,separators=(',',':')) + '\n').encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('experiment', choices=('throughput','memory'))
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--deps', type=Path, default=ROOT/'build/deps')
    parser.add_argument('--rounds', type=int)
    parser.add_argument('--sizes', nargs='+', type=int, choices=SIZES, default=SIZES)
    args = parser.parse_args()
    if args.rounds is not None and args.rounds < 1:
        parser.error('--rounds must be positive')
    if len(set(args.sizes)) != len(args.sizes):
        parser.error('--sizes must contain distinct payload sizes')
    rounds = args.rounds or (4 if args.experiment == 'throughput' else 3)
    deps = classpath(args.deps)
    args.out.mkdir(parents=True, exist_ok=False)
    jdk = Path(os.environ['JAVA_HOME']) / 'bin'
    rng = random.Random(81534)
    orders = {size: [] for size in args.sizes}
    for size, order in orders.items():
        while len(order) < rounds:
            modes = rng.sample(MODES,len(MODES))
            order.extend((modes, modes[::-1]))
    with tempfile.TemporaryDirectory() as tmp, (args.out/'forks.csv').open('w',newline='') as file:
        subprocess.run([jdk/'javac','--release','21','-proc:full','-cp',deps,'-processorpath',deps,
                        '-d',tmp,ROOT/'src/main/java/reftracker/RefTracker.java',
                        ROOT/'benchmarks/SlowHandoff.java'],check=True)
        cp = tmp + os.pathsep + deps
        writer = csv.writer(file)
        columns = ('messages_per_second','allocated_bytes_per_message') if args.experiment == 'throughput' else ('phase','heap_bytes','rss_kib')
        writer.writerow(('round','payload_bytes','mode',*columns))
        for i in range(rounds):
            for size in rng.sample(list(args.sizes),len(args.sizes)):
                for mode in orders[size][i]:
                    key = (i+1,size,mode)
                    if args.experiment == 'throughput':
                        result = Path(tmp) / f'{i+1}-{size}-{mode}.json'
                        values = throughput(jdk/'java',cp,size,mode,result,Path(tmp)/'jmh.log')
                        writer.writerow((*key,*values))
                    else:
                        for phase,values in memory(jdk/'java',cp,size,mode).items():
                            writer.writerow((*key,phase,*values))
                    file.flush()
                    print(*key,flush=True)
        if args.experiment == "throughput":
            archive_trials(Path(tmp),args.out/"jmh.jsonl.gz",args.sizes,rounds)


if __name__ == '__main__':
    main()
