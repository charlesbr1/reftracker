"""Check the Maven artifact against the exact instruction streams replayed by Lean."""
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lift import disassemble


def check(javap, verified, artifact):
    expected = {p.relative_to(verified).as_posix() for p in verified.rglob('*.class')}
    metadata = 'reftracker/package-info.class'
    with ZipFile(artifact) as jar, TemporaryDirectory() as tmp:
        out = Path(tmp)
        entries = [name for name in jar.namelist() if name.endswith('.class')]
        if len(entries) != len(set(entries)) or set(entries) - {metadata} != expected:
            raise ValueError(f'{artifact}: unexpected class inventory {entries}')
        if metadata in entries:
            package = disassemble(javap, artifact, 'reftracker.package-info')
            if not re.fullmatch(r'(?:Compiled from "package-info.java"\s+)?interface reftracker\.package-info\s*\{\s*\}\s*', package):
                raise ValueError(f'{artifact}: package metadata contains members')
        for name in expected:
            target = out / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(jar.read(name))
        subprocess.run([sys.executable, Path(__file__).with_name('lift.py'), javap, out, out / 'Lifted.lean'],
                       check=True, stdout=subprocess.DEVNULL)
        for file in [verified / 'Lifted.lean', *sorted(verified.glob('Replay_*.lean'))]:
            if file.read_bytes() != (out / file.name).read_bytes():
                raise ValueError(f'{artifact}: bytecode input differs in {file.name}')
    print(f'Verified instruction streams, handlers and lifted paths in {artifact.name}')


if __name__ == '__main__':
    check(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
