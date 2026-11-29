import Lean

namespace RefTracker.Detach

/- Cell identities and all surviving standby edges for one item. A cell stays
   exposed forever once it has been current: a paused caller may still install
   a new fresh leaf on it, even after the old edge was severed. A successful CAS
   publishes a never-before-published allocation private to its installing call. -/
structure Heap where
  current : Nat
  exposed : Nat → Bool
  edge : Nat → Option Nat
  moving : Option Nat

def put (f : Nat → α) (i : Nat) (v : α) := fun j => if j=i then v else f j

def initial : Heap := ⟨0,fun j => decide (j=0),fun _ => none,none⟩
inductive Step : Heap → Heap → Prop where
  | install (s) (x y : Nat) (callerHasCell : s.exposed x = true) (empty : s.edge x = none)
      (neverCurrent : s.exposed y = false) (privateCell : ∀ u, s.edge u ≠ some y)
      (notReserved : s.moving ≠ some y) :
    Step s {s with edge := put s.edge x (some y)}
  | cut (s) (y) (idle : s.moving = none) (prepared : s.edge s.current = some y) :
    Step s {s with edge := put s.edge s.current none, moving := some y}
  | move (s) (y) (ready : s.moving = some y) :
    Step s {s with exposed := put s.exposed y true, current := y, moving := none}
  | other (s) : Step s s  -- direct rearm, allocation failure, losing CAS and data operations

structure Good (s : Heap) : Prop where
  live : s.exposed s.current = true
  parents : ∀ u v, s.edge u = some v → s.exposed u = true
  leaves : ∀ u v, s.edge u = some v → s.exposed v = false
  unique : ∀ u v w, s.edge u = some w → s.edge v = some w → u=v
  reservedLeaf : ∀ v, s.moving = some v → s.exposed v = false
  noIncoming : ∀ u v, s.moving = some v → s.edge u ≠ some v

private theorem preserved {s t : Heap} (h : Good s) (op : Step s t) : Good t := by
  cases op with
  | other => exact h
  | install x y owner empty fresh privateCell free =>
    refine ⟨h.live,?_,?_,?_,h.reservedLeaf,?_⟩
    · intro u v edge
      by_cases same : u=x
      · simpa [same] using owner
      · exact h.parents u v (by simpa [put,same] using edge)
    · intro u v edge
      by_cases same : u=x
      · have ev : y=v := by simpa [put,same] using edge
        simpa [←ev] using fresh
      · exact h.leaves u v (by simpa [put,same] using edge)
    · intro u v w eu ev
      by_cases ux : u=x <;> by_cases vx : v=x
      · simp_all
      · have yw : y=w := by simpa [put,ux] using eu
        exact (privateCell v (by simpa [put,vx,←yw] using ev)).elim
      · have yw : y=w := by simpa [put,vx] using ev
        exact (privateCell u (by simpa [put,ux,←yw] using eu)).elim
      · exact h.unique u v w (by simpa [put,ux] using eu) (by simpa [put,vx] using ev)
    · intro u v mv edge
      by_cases ux : u=x
      · have yv : y=v := by simpa [put,ux] using edge
        exact free (yv ▸ mv)
      · exact h.noIncoming u v mv (by simpa [put,ux] using edge)
  | cut y idle present =>
    refine ⟨h.live,?_,?_,?_,?_,?_⟩
    · intro u v e
      by_cases eq : u=s.current <;> simp_all [put]
      exact h.parents u v e
    · intro u v e
      by_cases eq : u=s.current <;> simp_all [put]
      exact h.leaves u v e
    · intro u v w a b
      by_cases eu : u=s.current <;> by_cases ev : v=s.current <;> simp_all [put]
      exact h.unique u v w a b
    · intro v mv
      have eq : y=v := by simpa using mv
      exact eq ▸ h.leaves _ _ present
    · intro u v mv e
      have yv : y=v := by simpa using mv
      subst v
      by_cases eq : u=s.current
      · simp [put,eq] at e
      · exact eq (h.unique _ _ _ (by simpa [put,eq] using e) present)
  | move y present =>
    refine ⟨by simp [put],?_,?_,h.unique,by simp,by simp⟩
    · intro u v e
      by_cases uy : u=y <;> simp [put,uy,h.parents u v e]
    · intro u v e
      have vy : v ≠ y := by intro eq; exact h.noIncoming u y present (eq ▸ e)
      simp [put,vy,h.leaves u v e]

inductive Reach : Heap → Prop where
  | first : Reach initial
  | next {s t} : Reach s → Step s t → Reach t

theorem invariant {s} (path : Reach s) : Good s := by
  induction path with
  | first => constructor <;> simp [initial]
  | next _ step ih => exact preserved ih step

theorem no_successor_chain {s} (path : Reach s) {x y z : Nat}
    (edge : s.edge x = some y) : s.edge y ≠ some z := by
  have good := invariant path
  intro next
  have yes := good.parents y z next
  have no := good.leaves x y edge
  simp_all

theorem exposure_monotone {s t : Heap} (op : Step s t) {node : Nat} (known : s.exposed node = true) :
    t.exposed node = true := by
  cases op with
  | move y _ => by_cases same : node=y <;> simp [put,same,known]
  | _ => exact known

theorem move_always_fresh {s : Heap} (path : Reach s) {next old : Nat}
    (prepared : s.moving = some next) (oldHead : s.exposed old = true) : next ≠ old := by
  have never := (invariant path).reservedLeaf next prepared
  intro eq
  simp_all

#print axioms exposure_monotone
#print axioms move_always_fresh
#print axioms invariant
#print axioms no_successor_chain
end RefTracker.Detach
