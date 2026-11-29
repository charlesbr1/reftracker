"""Exhaustive interleavings of RefTracker's cell protocol. Python 3, no dependencies.

The fixtures give each checkout two initial strong rights (adopt + retain).
Callbacks are abstracted to issuing the next checkout with a unique id.
Each weak requester runs once. Actors can pause before every modeled RMW.
"""
from collections import Counter, deque
from typing import NamedTuple
import argparse
import json


class Actor(NamedTuple):
    pc: str
    cell: int = -1
    gen: int = -1
    observed: int = 0


class Cell(NamedTuple):
    word: int
    pins: int = 0
    revivals: int = 0  # ghost count; the real implementation stores a sticky boolean


class State(NamedTuple):
    gen: int
    cur: int
    published_id: bool
    world: tuple
    actors: tuple


DONE = Actor("done")
WAIT = Actor("wait")
START = Actor("weak")
OWNS = {"mark", "return-acquired", "held", "sampled", "failed-cas"}
PINNED = {"validated?", "admitted", "mark", "return-acquired", "return-failed"}


class Bad(Exception):
    pass


def replace(seq, i, value):
    return seq[:i] + (value,) + seq[i + 1:]


class Fixture:
    def __init__(self, generations, readers, duplicate, variant, mutant):
        self.generations = generations
        self.readers = readers
        self.duplicate = duplicate
        self.variant = variant
        self.mutant = mutant
        self.cover = Counter()
        self.rstart = 2 * generations

    def initial(self):
        actors = [Actor("held", 0, 0)] * 2 + [WAIT] * (self.rstart - 2)
        actors += [START] * self.readers + ([WAIT] if self.duplicate else [])
        return State(0, 0, True, (Cell(4),), tuple(actors))

    def verify(self, s):
        for cellno, cell in enumerate(s.world):
            rights = 0
            pins = 0
            for a in s.actors:
                if a.cell != cellno:
                    continue
                if a.pc in OWNS:
                    if cellno != s.cur or a.gen != s.gen:
                        raise Bad("un droit a été délivré pour la mauvaise incarnation")
                    rights += 1
                if a.pc in PINNED:
                    pins += 1
            if pins != cell.pins:
                raise RuntimeError("incohérence de modélisation des pins")
            if (cell.word & 1 and rights) or (not cell.word & 1 and cell.word != 2 * rights):
                raise Bad("le compteur ne correspond plus aux droits vivants")
            if cellno != s.cur and not cell.word & 1:
                raise Bad("une cellule détachée est redevenue active")

    def steps(self, s):
        mut = self.mutant
        for i, a in enumerate(s.actors):
            pc, k, g, sample = a
            if pc in ("done", "wait"):
                continue
            # Identical weak starters and identical checkout co-owners are symmetric.
            if pc == "weak" and any(b.pc == "weak" for b in s.actors[self.rstart:i]):
                continue
            if i < self.rstart and i % 2 and a == s.actors[i - 1]:
                continue
            w = s.world
            if k >= 0:
                c = w[k]
            emit = lambda newpc, label, world=w, obs=0: (
                f"{i} {label}", s._replace(world=world, actors=replace(
                    s.actors, i, Actor(newpc, k, g, obs) if newpc != "done" else DONE)))
            if pc == "weak":
                if s.published_id and s.gen < self.generations:
                    yield (f"{i} prévalide id{s.gen}", s._replace(actors=replace(
                        s.actors, i, Actor("snapshot", s.cur, s.gen))))
            elif pc == "snapshot":
                # ensureStandby precedes this pin. Fresh identities are materialized at detachment.
                yield emit("validated?", "pin", replace(w, k, c._replace(pins=c.pins + 1)))
            elif pc == "validated?":
                # The validations may be coalesced here: between successful id validation
                # and the numeric precheck a live pin forbids reuse in the meantime.
                valid = k == s.cur and g == s.gen and s.published_id
                if (valid or mut == "skip-revalidation") and c.word % 2 == 0:
                    yield emit("admitted", "valide avant FAA")
                else:
                    yield emit("return-failed", "rejette avant FAA")
            elif pc == "admitted":
                new = replace(w, k, c._replace(word=c.word + 2))
                if c.word % 2:
                    self.cover["faa-faible-apres-fermeture"] += 1
                    yield emit("return-failed", "FAA sur cellule fermée", new)
                elif c.word == 0:
                    self.cover["reactivation-zero"] += 1
                    yield emit("mark", "FAA 0→2", new)
                else:
                    yield emit("return-acquired", "FAA sur cellule vivante", new)
            elif pc == "mark":
                if c.revivals > 0:
                    self.cover["plusieurs-reactivations-meme-cellule"] += 1
                nr = c.revivals if mut == "omit-mark" else c.revivals + 1
                event = "omet la marque" if mut == "omit-mark" else "publie marque"
                yield emit("return-acquired", event, replace(w, k, c._replace(revivals=nr)))
            elif pc in ("return-acquired", "return-failed"):
                ok = pc == "return-acquired"
                lbl, ns = emit("held" if ok else "done", "unpin", replace(
                    w, k, c._replace(pins=c.pins - 1)))
                yield lbl, ns
                if ok and self.duplicate and i == self.rstart and s.actors[-1] == WAIT:
                    # A legal continuation after successful unpin: retain a co-owner
                    # before the weak requester starts returning its own right.
                    yield lbl + " puis retain", ns._replace(actors=replace(ns.actors,
                        len(ns.actors) - 1, Actor("held", k, g)), world=replace(
                        ns.world, k, ns.world[k]._replace(word=c.word + 2)))
            elif pc == "held":
                if self.variant == "cas-first":
                    yield emit("sampled", f"lit compteur {c.word}", obs=c.word)
                else:
                    yield emit("failed-cas", "prépare décrément FAA")
            elif pc == "sampled":
                if c.word != sample:
                    yield emit("failed-cas", "premier CAS échoue")
                elif sample == 2:
                    yield emit("elected", "CAS 2→fermé", replace(w, k, c._replace(word=1)))
                else:
                    yield emit("done", "CAS décrémente", replace(w, k, c._replace(word=sample-2)))
            elif pc == "failed-cas":
                last = c.word == 2
                yield emit("pending" if last else "done", f"FAA {c.word}→{c.word-2}",
                           replace(w, k, c._replace(word=c.word - 2)))
            elif pc == "pending":
                if c.word == 0:
                    if k != s.cur or g != s.gen:
                        yield f"{i} CAS retardé élu dans une autre génération", Bad(
                            "un ancien retour a fermé une autre génération")
                    else:
                        yield emit("elected", "CAS 0→fermé", replace(w, k, c._replace(word=1)))
                elif mut == "skip-close-cas":
                    if c.word % 2:
                        yield f"{i} recycle une cellule déjà fermée", Bad(
                            "le callback de recyclage peut être invoqué deux fois")
                    else:
                        yield f"{i} ferme malgré un droit vivant", Bad(
                            "un retour recycle pendant l'utilisation du payload")
                else:
                    if k != s.cur and g < s.gen:
                        self.cover["ancien-cas-sur-cellule-detachee"] += 1
                    yield emit("done", "CAS 0→fermé échoue")
            elif pc == "elected":
                lbl, ns = emit("choose", "efface id")
                yield lbl, ns._replace(published_id=False)
            elif pc == "choose":
                detach = (c.pins > 0 and mut != "ignore-pins") or (c.revivals and mut != "ignore-mark")
                self.cover["detachement" if detach else "reemploi"] += 1
                yield emit("detach" if detach else "reuse", "décide détachement" if detach else "décide réemploi")
            elif pc in ("detach", "reuse"):
                # Pool callback + assignment of a fresh id and optional initial retain.
                # No acquisition can succeed in the gap (the id is null).
                next_gen = s.gen + 1
                next_live = next_gen < self.generations
                newk = len(w) if pc == "detach" else k
                if next_live:
                    nc = Cell(4, 0 if pc == "detach" else c.pins)
                else:
                    # The terminal fixture stops *before* pool handoff. Do not reset
                    # the word to a fresh root right with no corresponding ghost owner.
                    nc = Cell(1, 0 if pc == "detach" else c.pins)
                if pc == "detach":
                    nw = w + (nc,)
                else:
                    nw = replace(w, k, nc)
                acts = replace(s.actors, i, DONE)
                if next_live:
                    acts = replace(acts, 2 * next_gen, Actor("held", newk, next_gen))
                    acts = replace(acts, 2 * next_gen + 1, Actor("held", newk, next_gen))
                yield (f"{i} recyclage {pc}, génération {next_gen}", State(
                    next_gen, newk, next_live, nw, acts))
            else:
                raise AssertionError(pc)


def explore(fx, trace_failure):
    first = fx.initial()
    q = deque([first])
    seen = {first: None}
    edges = finished = 0
    while q:
        s = q.popleft()
        choices = 0
        for event, dest in fx.steps(s):
            edges += 1
            choices += 1
            failure = dest if isinstance(dest, Bad) else None
            if failure is None and dest not in seen:
                try:
                    fx.verify(dest)
                except Bad as e:
                    failure = e
            if failure:
                witness = [event]
                if trace_failure:
                    while seen[s] is not None:
                        s, event = seen[s]
                        witness.append(event)
                    witness.reverse()
                return dict(states=len(seen), transitions=edges, violation=str(failure), witness=witness)
            if dest not in seen:
                seen[dest] = (s, event) if trace_failure else True
                q.append(dest)
        if not choices:
            if s.gen != fx.generations:
                raise Bad("l'exploration finit sans recycler une génération")
            finished += 1
    return dict(states=len(seen), transitions=edges, terminal_states=finished, coverage=fx.cover)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["cas-first", "faa"], default="cas-first")
    ap.add_argument("--case", choices=["reuse", "multiple"], default="reuse")
    ap.add_argument("--mutant", choices=["none", "omit-mark", "ignore-mark", "ignore-pins",
                     "skip-revalidation", "skip-close-cas"], default="none")
    args = ap.parse_args()
    reuse = args.case == "reuse"
    fx = Fixture(2 if reuse else 1, 1 if reuse else 2, not reuse, args.variant, args.mutant)
    res = explore(fx, args.mutant != "none")
    print(json.dumps(dict(variant=args.variant, case=args.case, mutant=args.mutant, **res),
                     ensure_ascii=False))
    assert ("violation" in res) == (args.mutant != "none")


if __name__ == "__main__":
    main()
