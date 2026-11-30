"""Check emitted Java bytecode on normal paths. Accept already-compiled classes."""
import os
import re
import subprocess
import sys
from functools import cache
from pathlib import Path

classes = Path(sys.argv[1])
bin_dir = Path(os.environ["JAVA_HOME"]) / "bin"
expected = {"RefTracker", "RefTracker$Cell", "RefTracker$Borrow"}
assert {p.stem for p in (classes / "reftracker").glob("RefTracker*.class")} == expected
methods = {}
for klass in ("RefTracker",):
    disassembly = subprocess.check_output([bin_dir / "javap", "-classpath", classes, "-p", "-c", "reftracker."+klass], text=True)
    for header, body in re.findall(r"^  ([^\n]*\([^\n]*\);)\n    Code:\n([^\n]*(?:\n .+)*)(?=\n|$)",
                                    disassembly, flags=re.M):
        instructions = re.findall(r"^[ \t]*(\d+):[ \t]+(\w+)[ \t]*(.*)$", body, re.M)
        methods[klass + " " + header] = {int(k): (op,args) for k,op,args in instructions}

def inspect(key, allowed_calls, max_rmw):
    code = methods[key]
    offsets = sorted(code)
    following = dict(zip(offsets, offsets[1:]))
    @cache
    def paths(at):
        op, args = code[at]
        if op == "athrow": return ()
        if op.endswith("return"): return ((0,0),)
        nxt = []
        if op.startswith("if") or op == "goto":
            nxt.append(int(args.split()[0]))
        if op != "goto":
            nxt.append(following[at])
        assert all(x > at for x in nxt), (key, at, nxt)
        suffixes = [p for x in nxt for p in paths(x)]
        if not suffixes: return ()
        assert op not in ("new", "anewarray", "newarray", "multianewarray", "monitorenter", "monitorexit",
                          "invokedynamic", "tableswitch", "lookupswitch"), (key, op)
        if op.startswith("invoke"):
            assert any(pat in args for pat in allowed_calls), (key, args)
        rmw = int("VarHandle." in args and any(n in args for n in ("getAndAdd:", "compareAndSet:", "getAndBitwiseOr:")))
        return tuple(set((steps+1, atomics+rmw) for steps,atomics in suffixes))
    all_paths = paths(0)
    assert all_paths and max(n for _,n in all_paths) == max_rmw, (key,all_paths)
    print(f"{key} — at most {max(n for n,_ in all_paths)+1} bytecode instructions locally, {max_rmw} RMW")
    return code

inspect("RefTracker public final boolean acquireReference(java.lang.String);",
        ("Objects.requireNonNull:", "Method acquireById:"), 0)
inspect("RefTracker public final boolean acquireReference(long);", ("Method acquireById:",), 0)
inspect("RefTracker private boolean matches(java.lang.String, long);", ("String.equals:",), 0)
inspect("RefTracker private boolean acquireById(java.lang.String, long);",
        ("Method matches:", "Cell.ensureStandby:", "Cell.admitProbe:",
         "VarHandle.getAndAdd:", "VarHandle.getAndBitwiseOr:"), 4)
inspect("RefTracker public final boolean retainOwnedReferences(int);",
        ("VarHandle.getAndAdd:",), 1)
inspect("RefTracker public final boolean retainOwnedReference();", ("Method retainOwnedReferences:",), 0)
inspect("RefTracker public final void releaseReference();", ("Method tryRetire:", "Method release:"), 0)
retire = inspect("RefTracker private boolean tryRetire();",
                 ("VarHandle.compareAndSet:", "VarHandle.getAndAdd:", "VarHandle.setVolatile:"), 3)
assert not any("Cell.PINS:" in args or "Worker" in args or "omain." in args for _,args in retire.values())
print("OK strong-path methods have acyclic bytecode and no allocation on normal returns; callback excluded")
print("OK production file compiles to the three expected classes")
