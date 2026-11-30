"""Render instruction-level proof witnesses. Lean checks each edge and its full continuation."""
import json


def state(pc, stack, loc):
    return pc, tuple(stack), tuple(sorted(loc.items()))


def render(name, code, handlers, initial, graph):
    imports = ['import JavaReturns'] if name == 'release' else []
    lines = ['import JvmPaths', 'import Lifted', *imports, 'namespace RefTracker.Bridge', 'open Jvm',
             'set_option maxRecDepth 16000', 'set_option maxHeartbeats 2400000',
             'private def code : Code']
    offsets = list(code)
    for pc, fall in zip(offsets, offsets[1:] + [offsets[-1]+1]):
        opcode, arg, symbol = map(json.dumps, code[pc])
        lines.append(f'  | {pc} => some (⟨{pc}, {opcode}, {arg}, {symbol}⟩, {fall})')
    lines.append('  | _ => none')
    hs = ', '.join(f'⟨{a},{b},{c},{json.dumps(t)}⟩' for a,b,c,t in handlers)
    successor = 'closeSuccessors' if name == 'closeBorrow' else 'successors'
    lines.append(f'private def step := {successor} code [{hs}]')
    terms, fragments, ids, outcomes = {}, {}, {}, {}

    def term(t):
        if t not in terms:
            children = [term(x) for x in t.args]
            rhs = ('.app ' + json.dumps(t.name) + ' [' + ','.join(children) + ']'
                   if children else '.atom ' + json.dumps(t.name))
            label = f'v{len(terms)}'
            lines.append(f'private def {label} : Term := {rhs}')
            terms[t] = label
        return terms[t]

    def fragment(events):
        if events not in fragments:
            contents = ','.join(f'({pc},{term(t)})' for pc,t in events)
            label = f'p{len(fragments)}'
            lines.append(f'private def {label} : Path := [{contents}]')
            fragments[events] = label
        return fragments[events]

    for idx, current in enumerate(sorted(graph, key=lambda cfg: -cfg[0])):
        pc, stack, loc = current
        stack = ','.join(map(term, stack))
        locals_ = ','.join(f'({i},{term(t)})' for i,t in loc)
        ids[current] = idx
        lines.append(f'private def c{idx} : Config := ⟨{pc},[{stack}],[{locals_}]⟩')
        edges, paths, proofs = [], [], []
        for events, target in graph[current]:
            path = fragment(events)
            if target is None:
                edges.append(f'({path},none)')
                paths.append(events)
                proofs.append('.terminal')
            else:
                child = ids[target]
                edges.append(f'({path},some c{child})')
                paths.extend(events+q for q in outcomes[target])
                proofs.append(f'.child cert{child}')
        outcomes[current] = paths
        result = ','.join(map(fragment,paths))
        lines.append(f'private def out{idx} : List Path := [{result}]')
        proof = '.done'
        for rule in reversed(proofs):
            proof = f'({rule} {proof})'
        lines.append(f'private theorem cert{idx} : Certified step c{idx} out{idx} :=\n'
                     f'  .node (edges := [{",".join(edges)}]) (by rfl) {proof}')
    i = ids[initial]
    lines.append(f'theorem {name}Replay : Certified step c{i} {name}Paths := cert{i}')
    lines.append(f'theorem {name}Exact (q : Path) : Executes step c{i} q ↔ q ∈ {name}Paths :=\n'
                 f'  exact_paths {name}Replay q')
    if name == 'probe':
        lines.extend([
            f'private def injected := faultAfterPin code [{hs}] 38 [(4,.atom "@1")]',
            'theorem postPinCleanup : (injected.bind (straight step 12)) = some [',
            '  (224,.app "faa" [.atom "PINS",.atom "@1",.atom "-1"]),',
            '  (229,.app "athrow" [.atom "fault"])] := by rfl'])
    if name == 'release':
        # The graph labels are generated; locate the actual singleton frames.
        frames = {cfg[0]: f'c{idx}' for cfg, idx in ids.items()}
        lines.extend([
            f'private def interrupted := faultAt code [{hs}] 4',
            'private def aborted : Path := [(1,.app "retire" [.atom "this"]),',
            '  (4,.app "throws" [.atom "fault"])]',
            '/-- The sole keyed return can win the CAS and rearm the cell. An error in',
            '    its parent after that normal child return can terminate it with zero dispatches. -/',
            'theorem electedWithoutDispatch : ∃ child ∈ retirePaths,',
            '    JavaReturns.form child = .fast true ∧ Contracts.wins child = true ∧',
            '    child.contains (201,.app "set" [.atom "RIGHTS",.atom "@1",.atom "2"]) = true ∧',
            f'    Executes interrupted {frames[0]} aborted ∧ JavaReturns.dispatches aborted = 0 := by',
            '  refine ⟨retirePaths.get ⟨17,by decide⟩,List.get_mem _ _ (by decide),by decide,by decide,by decide,?_,rfl⟩',
            f'  exact .next (c\' := {frames[1]}) (p := []) (by rfl) (.head _)',
            f'    (.next (c\' := {frames[4]}) (p := [(1,.app "retire" [.atom "this"])])',
            '      (by rfl) (.head _) (.stop (by rfl) (.head _)))',
            '#print axioms electedWithoutDispatch'])
    lines.append('end RefTracker.Bridge')
    return '\n'.join(lines) + '\n'
