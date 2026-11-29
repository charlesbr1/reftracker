"""One fresh JMH fork per cell; counterbalance the order across four independent rounds."""
from pathlib import Path
import argparse, csv, json, os, random, statistics, subprocess, tempfile
from libraries import classpath
root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--deps', type=Path, default=root/'build/deps')
parser.add_argument('--out', type=Path, required=True)
args = parser.parse_args()
args.out.mkdir(parents=True, exist_ok=False)
jdk = Path(os.environ['JAVA_HOME'])/'bin'
cp = classpath(args.deps)
rows = []
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([jdk/'javac','--release','21','-proc:full','-cp',cp,'-processorpath',cp,'-d',tmp,
                    root/'src/main/java/reftracker/RefTracker.java',root/'benchmarks/RingFanout.java'],check=True)
    rng = random.Random(98713)
    modes_list = ['native','netty','tracked','jetty','monitor','gc']
    sizes = ['64','256','512','1024','4096','16384','32768','65536']
    orders = {}
    for size in sizes:
        a, b = rng.sample(modes_list,len(modes_list)), rng.sample(modes_list,len(modes_list))
        orders[size] = [a,list(reversed(a)),b,list(reversed(b))]
    for round_no in range(1,5):
        for size in rng.sample(sizes,len(sizes)):
            modes = orders[size][round_no-1]
            for mode in modes:
                result = args.out/f'{round_no}-{size}-{mode}.json'
                command = [jdk/'java','-cp',tmp+os.pathsep+cp,'org.openjdk.jmh.Main','bench.RingFanout.publish',
                           '-p','mode='+mode,'-p','size='+size,'-t','1','-f','1','-wi','4','-w','350ms',
                           '-i','5','-r','350ms','-jvmArgs','-Xms128m -Xmx128m -XX:+UseG1GC','-foe','true',
                           '-prof','gc','-rf','json','-rff',str(result)]
                with (Path(tmp)/'jmh.log').open('w') as log:
                    status = subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
                if status.returncode: raise RuntimeError((Path(tmp)/'jmh.log').read_text()[-4000:])
                data, = json.loads(result.read_text())
                metric = data['primaryMetric']
                assert data['params']=={'mode':mode,'size':size} and metric['scoreUnit']=='ops/s'
                values, = metric['rawData']
                assert len(values)==5 and min(values)>0
                # The local path of the java executable is irrelevant to reproduction.
                data['jvm']='java'
                result.write_text(json.dumps([data],indent=2)+'\n')
                throughput = statistics.mean(values)/1e6
                allocation = data['secondaryMetrics']['gc.alloc.rate.norm']
                assert allocation['scoreUnit'] == 'B/op'
                rows.append((round_no,size,mode,throughput,allocation['score']))
                print(*rows[-1],flush=True)
                with (args.out/'progress.csv').open('a',newline='') as partial:
                    csv.writer(partial).writerow(rows[-1])
with (args.out/'forks.csv').open('w',newline='') as f:
    w=csv.writer(f); w.writerow(['round','bytes','mode','M_messages_s','bytes_allocated_per_message']); w.writerows(rows)

(args.out/"progress.csv").unlink(missing_ok=True)
