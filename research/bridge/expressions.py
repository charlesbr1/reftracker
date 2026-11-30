"""Lower the guarded numeric and key-comparison paths to executable Lean expressions."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Value:
    kind: str
    code: str | tuple[str, str]


def function(name, traces):
    """Emit path conditions and results. Even an unrecognized or missing path cannot imply success."""
    key = name == 'matches'
    args = ('(text : Option String) (number : Word) (f : CheckoutKey.Fields)' if key else
            '(additional : Int) (current : Nat) (readRights : Nat → Word)')
    result_type = 'Bool' if key else 'OwnedResult'
    lines = [f'def {name}Java {args} : Option {result_type} :=']
    for path in traces:
        vals = {'this':Value('self','this'), 'text':Value('text','text'),
                'number':Value('word','number'), 'additional':Value('int','additional')}
        conditions, effects = [], []

        def expr(t):
            if not t.args:
                if t.name in vals:
                    return vals[t.name]
                if t.name.lstrip('-').isdigit():
                    return Value('literal',t.name)
                return Value('symbol',t.name)
            a, *tail = [expr(x) for x in t.args]
            if t.name == 'i2l':
                assert a.kind == 'int'
                return Value('word',f'(BitVec.ofInt 64 {a.code})')
            b, = tail
            assert a.kind in ('word','literal') and b.kind in ('word','literal')
            if t.name == 'lcmp':
                return Value('comparison',(a.code,b.code))
            operator = {'lushr':'>>>','lmul':'*','lsub':'-'}[t.name]
            if t.name == 'lushr':
                assert b.kind == 'literal' and 0 <= int(b.code) < 64
            return Value('word',f'(({a.code} : Word) {operator} {b.code})')

        for pc, t in path:
            args = [expr(x) for x in t.args]
            op = t.name
            if op.startswith('read '):
                receiver, = args
                if op == 'read reftracker/RefTracker$Cell.rights:J':
                    assert receiver.kind == 'cell'
                    value = Value('word',f'(readRights {receiver.code})')
                else:
                    assert receiver.kind == 'self'
                    value = {'read current:Lreftracker/RefTracker$Cell;':Value('cell','current'),
                             'read zeroId:Z':Value('bool','f.zero'), 'read numericId:J':Value('word','f.number'),
                             'read id:Ljava/lang/String;':Value('text','f.text')}[op]
                vals['@'+str(pc)] = value
            elif op == 'equals':
                a,b=args
                assert a.kind == b.kind == 'text'
                vals['@'+str(pc)] = Value('bool',f'(decide ({a.code} = {b.code}))')
            elif op.startswith('if'):
                operation,taken = op.split()
                a, = args
                if operation == 'ifnull':
                    assert a.kind == 'text'
                    cond = f'{a.code} = none'
                elif a.kind == 'comparison':
                    u,v = a.code
                    cond = {'ifeq':f'({u} : Word) = {v}', 'ifne':f'({u} : Word) ≠ {v}', 'ifle':f'({u} : Word).toInt ≤ ({v} : Word).toInt'}[operation]
                else:
                    assert a.kind == 'int'
                    cond = {'ifne':f'{a.code} ≠ 0','ifge':f'{a.code} ≥ 0'}[operation]
                conditions.append(('¬ ' if taken == 'no' else '') + '(' + cond + ')')
            elif op == 'faa':
                h,c,d = args
                assert not key and h.code == 'RIGHTS' and c.kind == 'cell' and d.kind == 'word'
                effects.append(f'(.credit {c.code} {d.code})')
            elif op == 'new IllegalArgumentException' and not key:
                vals['@'+str(pc)] = Value('negative','negative')
            elif op == 'init IllegalArgumentException' and not key:
                assert args[0].kind=='negative'
            elif op == 'athrow' and not key:
                assert args[0].kind=='negative' and not effects
                result = '.negative'
            elif op == 'ireturn':
                ret, = args
                if key:
                    result = ret.code if ret.kind=='bool' else {'1':'true','0':'false'}[ret.code]
                elif effects:
                    assert len(effects)==1 and ret.code=='1'
                    result = effects[0]
                else:
                    result = {'1':'.noop','0':'.refused'}[ret.code]
            else:
                raise ValueError(f'Unsupported effect {op} in {name}')
        lines.append('  if ' + ' ∧ '.join(conditions) + f' then some {result} else')
    return lines + ['  none']
