"""Schedule the unmodified 2017 release; check the live count and next checkout."""
from pathlib import Path
import hashlib, os, subprocess, tempfile
base=Path(__file__).resolve().parent
source=base.parent/'bench/mail/RefTracker.java'
jdk=Path(os.environ['JAVA_HOME'])/'bin'
print('2017 SHA-256',hashlib.sha256(source.read_bytes()).hexdigest(),flush=True)
with tempfile.TemporaryDirectory() as tmp:
    subprocess.run([jdk/'javac','--release','21','--add-modules','jdk.jdi','-g','-Xlint:all','-Werror','-d',tmp,source,base/'RetourRetarde.java'],check=True)
    subprocess.run([jdk/'java','--add-modules','jdk.jdi','-ea','-cp',tmp,'RetourRetarde',source],check=True)
