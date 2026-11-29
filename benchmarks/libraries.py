from pathlib import Path
import hashlib, os, sys
from urllib.request import urlopen
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"research/bench"))
from mesurer import dependencies

def classpath(directory):
    deps=directory.resolve()
    cp=dependencies(deps)
    artifacts=[
     ('com.lmax','disruptor','4.0.0','c2ba80841541272bc815bcadab910d2d716aa563eca15762450ab4c889440505'),
     ('org.eclipse.jetty','jetty-io','12.0.41','d1f5af592f5833facebd5799b88ec818a86feace9fe0b9093a7609c945f62cbc'),
     ('org.eclipse.jetty','jetty-util','12.0.41','2f301ac9fb613ad21b6b4cc0d5659f4663ba953a779ed8abc670f84cb196775a'),
     ('org.slf4j','slf4j-api','2.0.17','7b751d952061954d5abfed7181c1f645d336091b679891591d63329c622eb832'),
     ('org.apache.commons','commons-pool2','2.13.1','f77a5060d6936a9144023584232f9de3f2248f1abfe156e9d31795f18770674f')]
    for group,name,version,digest in artifacts:
        jar=deps/f'{name}-{version}.jar'
        if not jar.exists(): jar.write_bytes(urlopen(f"https://repo.maven.apache.org/maven2/{group.replace('.','/')}/{name}/{version}/{jar.name}",timeout=40).read())
        assert hashlib.sha256(jar.read_bytes()).hexdigest()==digest
        cp+=os.pathsep+str(jar)
    return cp
