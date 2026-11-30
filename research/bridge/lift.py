"""Lift forward JVM paths to symbolic operand-stack traces. Unknown instructions fail closed."""
from dataclasses import dataclass
from pathlib import Path
import json
import re
import subprocess
import sys

from expressions import function
from certificate import render, state

CELL = 'reftracker/RefTracker$Cell'
VH = 'Ljava/lang/invoke/VarHandle;'
C = f'L{CELL};'
ROOT = 'Lreftracker/RefTracker;'
BORROW = 'Lreftracker/RefTracker$Borrow;'
CONSUMER = 'Ljava/util/function/Consumer;'
STRING = 'Ljava/lang/String;'


def disassemble(javap, classes, name):
    return subprocess.check_output([javap, '-classpath', classes, '-p', '-s', '-c', name], text=True)


def method(text, signature, descriptor):
    start = '\n  ' + signature + ';\n    descriptor: ' + descriptor + '\n    Code:\n'
    if text.count(start) != 1:
        raise ValueError('Missing or ambiguous method: ' + signature)
    section = text.split(start)[1].split('\n\n')[0].rstrip().removesuffix('\n}')
    code, _, handlers = section.partition('    Exception table:')
    rows = {}
    for line in code.splitlines():
        if not line.strip() or line == '}':
            continue
        match = re.fullmatch(r'\s*(\d+):\s+(\w+)\s*(.*)', line)
        if not match:
            raise ValueError(line)
        pc, op, rest = match.groups()
        arg, _, symbol = rest.partition('// ')
        rows[int(pc)] = op, arg.strip(), symbol.strip()
    return rows, handlers


@dataclass(frozen=True)
class Term:
    name: str
    args: tuple = ()



def term(name, *args):
    return Term(str(name), args)


def paths(code, locals_, handlers="", *, interrupt_close=False):
    catches = []
    for line in handlers.splitlines():
        if line.strip() and not line.lstrip().startswith("from"):
            match = re.fullmatch(r"\s*(\d+)\s+(\d+)\s+(\d+)\s+(any|Class [^ ]+)",line)
            if not match:
                raise ValueError(line)
            a,b,c,kind = match.groups()
            if kind not in ('any', 'Class java/lang/Throwable', 'Class java/lang/Error'):
                raise ValueError('Unmodelled catch type: ' + kind)
            catches.append((int(a),int(b),int(c),kind))
    offsets = sorted(code)
    next_pc = dict(zip(offsets, offsets[1:]))

    graph = {}

    def walk(pc, stack, loc, trace):
        current = state(pc, reversed(stack), loc)
        edges = graph.setdefault(current, [])
        start = len(trace)

        def add(trace, target):
            edge = (tuple(trace[start:]), target)
            if edge not in edges:
                edges.append(edge)

        def visit(target, next_stack, next_locals, history):
            add(history, state(target, reversed(next_stack), next_locals))
            return walk(target, next_stack, next_locals, history)

        def stop(history):
            add(history, None)
            return history


        op, arg, symbol = code[pc]
        stack = stack.copy()
        loc = loc.copy()
        trace = trace.copy()

        def record(name, *args):
            trace.append((pc, term(name, *args)))
            return term(f'@{pc}')

        def throwing(kind):
            thrown = term(f'!{pc}')
            exception = trace + [(pc,term('throws',thrown))]
            handled = ('any','Class java/lang/Throwable','Class '+kind)
            handler = next((c for a,b,c,t in catches if a <= pc < b and t in handled),None)
            if handler is None:
                yield stop(exception)
            else:
                if handler <= pc:
                    raise ValueError('Unsupported backwards exception edge')
                yield from visit(handler,[thrown],loc,exception)

        # Deliver one VM error before any instruction in close's protected clear.
        # The JVM discards the operand stack and retains this frame's locals.
        if interrupt_close and any(a <= pc < b for a,b,_,_ in catches):
            yield from throwing('java/lang/Error')

        if op.startswith(('aload', 'iload', 'lload')):
            index = op.partition('_')[2] or arg
            stack.append(loc[int(index)])
        elif op.startswith(('astore', 'istore', 'lstore')):
            index = op.partition('_')[2] or arg
            loc[int(index)] = stack.pop()
        elif op in ('aconst_null', 'lconst_0', 'lconst_1', 'iconst_0', 'iconst_1'):
            stack.append(term(op.split('_')[1]))
        elif op == 'ldc2_w' and re.fullmatch(r'long -?\d+l', symbol):
            stack.append(term(symbol[5:-1]))
        elif op == 'getstatic' and symbol in ['Field '+name+':'+VH for name in ('STANDBY','PINS','STARTS')]:
            stack.append(term(symbol[6:].split(':')[0]))
        elif op == 'getstatic' and symbol in [f'Field {CELL}.{name}:{VH}' for name in ('PINS', 'RIGHTS')]:
            stack.append(term(symbol.split('.')[1].split(':')[0]))
        elif op in ('getfield','putfield') and symbol.startswith('Field '):
            field = symbol[6:]
            if op == 'getfield':
                stack.append(record('read '+field, stack.pop()))
            else:
                value = stack.pop()
                record('write '+field, stack.pop(), value)
        elif op in ('invokevirtual','invokestatic','invokeinterface'):
            method_name, desc = symbol.removeprefix('Method ').removeprefix('InterfaceMethod ').split(':',1)
            calls = {
                ('java/util/Objects.requireNonNull','(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;'): (2,'nonnull',True),
                ('acquireById',f'({STRING}J)Z'): (2,'acquire',True),
                ('acquireReference',f'({STRING})Z'): (1,'acquireText',True),
                ('acquireReference','(J)Z'): (1,'acquireLong',True),
                ('useAcquired',f'({ROOT}{CONSUMER})Z'): (2,'use',True),
                ('java/util/concurrent/BlockingQueue.take','()Ljava/lang/Object;'): (0,'take',True),
                ('java/util/Queue.remove','()Ljava/lang/Object;'): (0,'remove',True),
                ('java/util/Queue.poll','()Ljava/lang/Object;'): (0,'poll',True),
                ('java/util/function/Supplier.get','()Ljava/lang/Object;'): (0,'allocate',True),
                ('reftracker/RefTracker.borrowAcquired',f'({ROOT}){BORROW}'): (1,'borrow',True),
                ('borrowAcquired',f'({ROOT}){BORROW}'): (1,'borrow',True),
                ('requireUnsetId','()V'): (0,'ensureUnset',False),
                ('tryRetire','()Z'): (0, 'retire', True),
                ('release','()V'): (0, 'recycle', False),
                ('releaseReference','()V'): (0, 'release', False),
                ('reftracker/RefTracker.releaseReference','()V'): (0, 'release', False),
                ('reftracker/RefTracker.dropAfterFailure','(Lreftracker/RefTracker;Ljava/lang/Throwable;)V'): (2,'cleanup',False),
                ('dropAfterFailure','(Lreftracker/RefTracker;Ljava/lang/Throwable;)V'): (2,'cleanup',False),
                ('java/lang/Throwable.addSuppressed','(Ljava/lang/Throwable;)V'): (1,'suppress',False),
                ('java/util/function/Consumer.accept','(Ljava/lang/Object;)V'): (1,'accept',False),
                ('java/lang/Thread.currentThread','()Ljava/lang/Thread;'): (0,'thread',True),
                ('retainOwnedReferences','(I)Z'): (1,'retainMany',True),
                ('matches', '(Ljava/lang/String;J)Z'): (2, 'matches', True),
                ('java/lang/String.equals', '(Ljava/lang/Object;)Z'): (1, 'equals', True),
                (CELL+'.admitProbe', '()Z'): (0, 'admit', True),
                (CELL+'.ensureStandby', '()V'): (0, 'prepare', False),
                ('java/lang/invoke/VarHandle.getAndAdd', f'({C}J)J'): (2, 'faa', True),
                ('java/lang/invoke/VarHandle.getAndAdd', f'({C}J)V'): (2, 'faa', False),
                ('java/lang/invoke/VarHandle.getAndBitwiseOr', f'({C}J)V'): (2, 'or', False),
                ('java/lang/invoke/VarHandle.compareAndSet',f'({C}Ljava/lang/Void;{C})Z'): (3,'cas',True),
                ('java/lang/invoke/VarHandle.compareAndSet', f'({C}JJ)Z'): (3, 'cas', True),
                ('java/lang/invoke/VarHandle.setVolatile', f'({C}J)V'): (2, 'set', False),
            }
            n, name, returns = calls[method_name, desc]
            args = [stack.pop() for _ in range(n + (op != "invokestatic"))][::-1]
            value = record(name, *args)
            # Arbitrary application actions and recycle callbacks can throw any Throwable.
            if name in ('accept','release','cleanup','suppress','recycle','take','remove','poll','allocate'):
                yield from throwing('java/lang/Throwable')
            elif name == 'prepare':
                yield from throwing('java/lang/Error')
            elif name in ('matches','nonnull','acquireText','acquireLong','acquire','use','borrow','ensureUnset'):
                yield from throwing('java/lang/Throwable')
            if returns:
                stack.append(value)
        elif op in ('lcmp','land','lushr','lsub','lmul'):
            right = stack.pop()
            stack.append(term(op, stack.pop(), right))
        elif op == 'i2l':
            stack.append(term(op, stack.pop()))
        elif op == 'checkcast' and symbol in ('class java/lang/String','class reftracker/RefTracker'):
            stack.append(record('cast '+symbol.split('/')[-1],stack.pop()))
        elif op == 'pop':
            stack.pop()
        elif op == 'new' and symbol == 'class '+CELL:
            stack.append(record('new Cell'))
            yield from throwing('java/lang/Error')
        elif op == 'invokespecial' and symbol in (f'Method {CELL}."<init>":()V','Method "<init>":()V'):
            record('init Cell',stack.pop())
        elif op == 'new' and symbol == 'class reftracker/RefTracker$Borrow':
            stack.append(record('new Borrow'))
            yield from throwing('java/lang/Error')
        elif op == 'invokespecial' and symbol == f'Method reftracker/RefTracker$Borrow."<init>":({ROOT})V':
            item = stack.pop()
            record('init Borrow',stack.pop(),item)
            yield from throwing('java/lang/Error')
        elif op == 'invokespecial' and symbol == 'Method java/lang/Object.clone:()Ljava/lang/Object;':
            copy = record('objectClone', stack.pop())
            yield from throwing('java/lang/CloneNotSupportedException')
            stack.append(copy)
        elif op == 'invokespecial' and symbol == 'Method java/lang/Object."<init>":()V':
            record('init Object', stack.pop())
        elif op == 'new' and symbol in ('class java/lang/IllegalArgumentException','class java/lang/IllegalStateException'):
            stack.append(record('new '+symbol.split('/')[-1]))
        elif op == 'dup':
            stack.append(stack[-1])
        elif op == 'ldc' and symbol.startswith('String '):
            stack.append(term(symbol))
        elif op == 'invokespecial' and symbol in [f'Method java/lang/{n}."<init>":(Ljava/lang/String;)V' for n in ("IllegalArgumentException","IllegalStateException")]:
            message = stack.pop()
            record('init '+symbol.split('/')[2].split('.')[0], stack.pop(), message)
        elif op == 'return':
            if stack: raise ValueError('Nonempty stack on void return')
            yield stop(trace + [(pc,term('return'))])
            return
        elif op in ('ireturn', 'areturn', 'athrow'):
            record(op, stack.pop())
            if stack:
                raise ValueError('Unconsumed stack at return')
            yield stop(trace)
            return
        elif op == 'goto' or op in ('ifnull','ifeq','ifne','ifle','iflt','ifge','if_acmpne','if_acmpeq','ifnonnull'):
            dest = int(arg)
            if dest <= pc or dest not in code:
                raise ValueError('Expected forward branch to an instruction')
            if op == 'goto':
                yield from visit(dest, stack, loc, trace)
            else:
                operands = [stack.pop() for _ in range(2 if op in ('if_acmpne','if_acmpeq') else 1)][::-1]
                for target, taken in [(dest,'yes'),(next_pc[pc],'no')]:
                    if op in ('ifeq','ifne') and operands[0] in (term('0'),term('1')):
                        truth = (operands[0] == term('0')) == (op == 'ifeq')
                        if truth != (taken == 'yes'):
                            continue
                    guard = term(op + ' ' + taken, *operands)
                    yield from visit(target, stack, loc, trace + [(pc,guard)])
            return
        else:
            raise ValueError(f'Unsupported instruction {pc}: {op} {arg} {symbol}')
        yield from visit(next_pc[pc], stack, loc, trace)
    loc = {i:term(v) for i,v in locals_.items()}
    found = list(walk(0, [], loc, []))
    return found, graph, catches, state(0, [], loc)


def main():
    if not __debug__:
        raise RuntimeError('Checks require Python assertions enabled')
    javap, classes, out = sys.argv[1:]
    expected = {f'reftracker/{name}.class' for name in ('RefTracker', 'RefTracker$Cell', 'RefTracker$Borrow', 'PoolCheckout')}
    emitted = {f.relative_to(classes).as_posix() for f in Path(classes).rglob('*.class')}
    if emitted != expected:
        raise ValueError(f'Unclassified production class inventory: {sorted(emitted ^ expected)}')
    tracker = disassemble(javap,classes,'reftracker.RefTracker')
    cell = disassemble(javap,classes,'reftracker.RefTracker$Cell')
    pool = disassemble(javap,classes,'reftracker.PoolCheckout')
    borrow = disassemble(javap, classes, 'reftracker.RefTracker$Borrow')
    if 'private volatile java.lang.Thread owner;' not in borrow:
        raise ValueError('Borrow.owner must be volatile')
    for decl in ['volatile java.lang.String id;', 'volatile long numericId;', 'volatile boolean zeroId;',
                 'volatile reftracker.RefTracker$Cell current;']:
        if decl not in tracker:
            raise ValueError(decl)
    if 'private volatile reftracker.RefTracker$Cell standby;' not in cell:
        raise ValueError('Cell.standby must be volatile')
    for name in ('pins','rights','starts'):
        if f'private volatile long {name};' not in cell:
            raise ValueError(name)
    # Check the resolved VarHandle targets in the successful class-initialization path.
    code, handlers = method(cell, 'static {}', '()V')
    expected_ops = ['invokestatic', 'astore_0']
    for field_type in ('getstatic', 'getstatic', 'ldc', 'getstatic'):
        expected_ops += ['aload_0', 'ldc', 'ldc', field_type, 'invokevirtual', 'putstatic']
    expected_ops += ['goto', 'astore_0', 'new', 'dup', 'aload_0', 'invokespecial', 'athrow', 'return']
    if ([op for op, _, _ in code.values()] != expected_ops
            or code[59][1] != '72' or code[63][2] != 'class java/lang/ExceptionInInitializerError'
            or code[68][2] != 'Method java/lang/ExceptionInInitializerError."<init>":(Ljava/lang/Throwable;)V'
            or handlers.split() != ['from', 'to', 'target', 'type', '0', '59', '62', 'Class',
                                     'java/lang/ReflectiveOperationException']):
        raise ValueError('Unexpected class initialization control flow')
    init = cell.split('  static {};')[1].split('goto')[0]
    constants = re.findall(r'// (?:class|string|String|Field|Method) ([^\n]+)', init)
    expected = ['java/lang/invoke/MethodHandles.lookup:()Ljava/lang/invoke/MethodHandles$Lookup;']
    for field, typ in [('rights','long'),('pins','long'),('standby','cell'),('starts','long')]:
        expected += [CELL,field,'java/lang/Long.TYPE:Ljava/lang/Class;' if typ=='long' else CELL,
                     'java/lang/invoke/MethodHandles$Lookup.findVarHandle:(Ljava/lang/Class;Ljava/lang/String;Ljava/lang/Class;)Ljava/lang/invoke/VarHandle;',
                     field.upper()+':'+VH]
    if constants != expected:
        raise ValueError('Unexpected VarHandle initialization')
    result = ['import Trace', 'import CheckoutKey', 'namespace RefTracker.Bridge']
    seen = set()
    for name, sig, desc, loc in [
        ('poolInit','private reftracker.PoolCheckout()','()V',{0:'this'}),
        ('poolScoped','public static <T extends reftracker.RefTracker> reftracker.RefTracker$Borrow<T> scoped(T)',
         f'({ROOT}){BORROW}',{0:'owned'}),
        ('poolWait','public static <T> T takeOrWait(java.util.concurrent.BlockingQueue<? extends T>) throws java.lang.InterruptedException',
         '(Ljava/util/concurrent/BlockingQueue;)Ljava/lang/Object;',{0:'stock'}),
        ('poolThrow','public static <T> T takeOrThrow(java.util.Queue<? extends T>)',
         '(Ljava/util/Queue;)Ljava/lang/Object;',{0:'stock'}),
        ('poolAllocate','public static <T> T takeOrAllocate(java.util.Queue<? extends T>, java.util.function.Supplier<? extends T>)',
         '(Ljava/util/Queue;Ljava/util/function/Supplier;)Ljava/lang/Object;',{0:'stock',1:'allocator'}),
        ('cloneTracker','protected java.lang.Object clone() throws java.lang.CloneNotSupportedException',
         '()Ljava/lang/Object;',{0:'this'}),
        ('initTracker','protected reftracker.RefTracker()', '()V',{0:'this'}),
        ('initCell','private reftracker.RefTracker$Cell()','()V',{0:'this'}),
        ('admit','private boolean admitProbe()','()Z',{0:'this'}),
        ('prepare','private void ensureStandby()','()V',{0:'this'}),
        ('matches','private boolean matches(java.lang.String, long)','(Ljava/lang/String;J)Z',{0:'this',1:'text',2:'number'}),
        ('owned','public final boolean retainOwnedReferences(int)','(I)Z',{0:'this',1:'additional'}),
        ('probe','private boolean acquireById(java.lang.String, long)','(Ljava/lang/String;J)Z',{0:'this',1:'text',2:'number'}),
        ('retire','private boolean tryRetire()','()Z',{0:'this'}),
        ('release','public final void releaseReference()','()V',{0:'this'}),
        ('releaseText','public final void releaseReference(java.lang.String)','(Ljava/lang/String;)V',{0:'this',1:'text'}),
        ('releaseLong','public final void releaseReference(long)','(J)V',{0:'this',1:'number'}),
        ('retainOne','public final boolean retainOwnedReference()','()Z',{0:'this'}),
        ('use','private static <T extends reftracker.RefTracker> boolean useAcquired(T, java.util.function.Consumer<? super T>)',
         '(Lreftracker/RefTracker;Ljava/util/function/Consumer;)Z',{0:'item',1:'action'}),
        ('cleanup','private static void dropAfterFailure(reftracker.RefTracker, java.lang.Throwable)',
         '(Lreftracker/RefTracker;Ljava/lang/Throwable;)V',{0:'item',1:'exception'}),
        ('getBorrow','public T get()','()Lreftracker/RefTracker;',{0:'this'}),
        ('closeBorrow','public void close()','()V',{0:'this'}),
        ('initBorrow','private reftracker.RefTracker$Borrow(T)',f'({ROOT})V',{0:'this',1:'item'}),
        ('borrowNew','static <T extends reftracker.RefTracker> reftracker.RefTracker$Borrow<T> borrowAcquired(T)',
         f'({ROOT}){BORROW}',{0:'item'}),
        ('acquireText','public final boolean acquireReference(java.lang.String)',f'({STRING})Z',{0:'this',1:'text'}),
        ('acquireLong','public final boolean acquireReference(long)','(J)Z',{0:'this',1:'number'}),
        *[(f'tryUse{tag}',f'public static <T extends reftracker.RefTracker> boolean tryUse(T, {java}, java.util.function.Consumer<? super T>)',
           f'({ROOT}{desc}{CONSUMER})Z',{0:'item',1:'key',action:'action'})
          for tag,java,desc,action in [('Text','java.lang.String',STRING,2),('Long','long','J',3)]],
        *[(f'tryBorrow{tag}',f'public static <T extends reftracker.RefTracker> reftracker.RefTracker$Borrow<T> tryBorrow(T, {java})',
           f'({ROOT}{desc}){BORROW}',{0:'item',1:'key'})
          for tag,java,desc in [('Text','java.lang.String',STRING),('Long','long','J')]],
        ('setText','protected final void setCheckoutId(java.lang.String)',f'({STRING})V',{0:'this',1:'text'}),
        ('setLong','protected final void setCheckoutId(long)','(J)V',{0:'this',1:'number'}),
        ('ensureUnset','private void requireUnsetId()','()V',{0:'this'})]:
        owner = (pool if name.startswith("pool") else cell if name in ("initCell","prepare","admit") else
                 borrow if name in ("getBorrow","closeBorrow","initBorrow") else tracker)
        seen.add((owner,sig,desc))
        code, handlers = method(owner,sig,desc)
        if handlers.strip() and name not in ('probe','use','cleanup','borrowNew','closeBorrow'):
            raise ValueError('Unexpected exception handlers in ' + name)
        traces, graph, catches, start = paths(code,loc,handlers,interrupt_close=name == "closeBorrow")
        Path(out).with_name('Replay_' + name + '.lean').write_text(render(name,code,catches,start,graph))
        terms = {}
        def intern(t):
            if t not in terms:
                children = [intern(child) for child in t.args]
                rhs = ('.app ' + json.dumps(t.name) + ' [' + ', '.join(children) + ']'
                       if children else '.atom ' + json.dumps(t.name))
                label = f'{name}Op{len(terms)}'
                result.append(f'private def {label} : Term := {rhs}')
                terms[t] = label
            return terms[t]
        labels = []
        for i, trace in enumerate(traces):
            row = ', '.join(f'({pc}, {intern(value)})' for pc,value in trace)
            label = f'{name}Path{i}'
            result.append(f'private def {label} : Path := [{row}]')
            labels.append(label)
        result.append(f'def {name}Paths : List Path := [' + ', '.join(labels) + ']')
        if name in ('owned', 'matches'):
            result.extend(function(name, traces))
        print(f'{name}: {len(traces)} forward paths')
    # A new concrete method cannot silently fall outside the inventory.
    for owner in (tracker, cell, borrow, pool):
        for sig, desc in re.findall(r'^  ([^\n]+);\n    descriptor: (\S+)\n    Code:', owner, re.M):
            if (owner,sig,desc) not in seen and not (owner == cell and sig == 'static {}'):
                raise ValueError(f'Unclassified method: {sig} {desc}')
    Path(out).write_text('\n'.join(result+['end RefTracker.Bridge','']))


if __name__ == '__main__':
    main()
