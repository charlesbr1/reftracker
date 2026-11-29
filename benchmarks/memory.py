"""Collect live heap and process RSS using three independent JVMs per configuration (macOS/Linux)."""
from pathlib import Path
import argparse, csv, os, random, subprocess, tempfile
from libraries import classpath
root=Path(__file__).resolve().parents[1]
p=argparse.ArgumentParser()
p.add_argument('--out',type=Path,required=True)
p.add_argument('--deps',type=Path,default=root/'build/deps')
args=p.parse_args()
cp=classpath(args.deps)
args.out.mkdir(parents=True,exist_ok=False)
jdk=Path(os.environ['JAVA_HOME'])/'bin'
modes='GC SYNCHRONIZED REFTRACKER REFTRACKER_ID NETTY JETTY RING COMMONS'.split()
with tempfile.TemporaryDirectory() as tmp, (args.out/'forks.csv').open('w',newline='') as file:
    subprocess.run([jdk/'javac','--release','21','-cp',cp,'-d',tmp,root/'src/main/java/reftracker/RefTracker.java',
                    root/'benchmarks/HeapFootprint.java'],check=True)
    w=csv.writer(file); w.writerow(['round','mode','payload_bytes','frames','phase','heap_bytes','rss_kib'])
    rng=random.Random(7291)
    for iteration in range(1,4):
        cells=[(m,s) for m in modes for s in (64,256,512,1024,4096,16384,32768,65536)]; rng.shuffle(cells)
        for mode,size in cells:
            count=min(16384, (64 * 1024 * 1024) // size)
            cmd=[jdk/'java','-Xms128m','-Xmx128m','-XX:+UseG1GC','-cp',tmp+os.pathsep+cp,
                 'bench.HeapFootprint',mode,str(size),str(count)]
            with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True) as proc:
                for phase in ('baseline','active','idle'):
                    line=proc.stdout.readline().split()
                    if len(line)!=2 or line[0]!=phase: raise RuntimeError((mode,size,phase,line))
                    rss=int(subprocess.check_output(['ps','-o','rss=','-p',str(proc.pid)],text=True).strip())
                    w.writerow([iteration,mode,size,count,phase,int(line[1]),rss]); file.flush()
                    proc.stdin.write('x'); proc.stdin.flush()
                if proc.wait(timeout=20): raise RuntimeError((mode,size,'exit'))
            print(iteration,mode,size,flush=True)
