import Volatile

namespace RefTracker.Bridge.Joint

abbrev Word := BitVec 64

/-- Object identity is part of a Java field location, even after detachment. -/
inductive Loc where
  | rights (cell : Nat) | pins (cell : Nat) | starts (cell : Nat) | standby (cell : Nat)
  | owner (handle : Nat)
  | current (item : Nat) | text (item : Nat) | number (item : Nat) | zero (item : Nat)
  deriving DecidableEq

inductive Value where
  | word (value : Word) | ref (identity : Option Nat) | text (key : Option String) | flag (b : Bool)
  deriving DecidableEq

/-- For a CAS the old value is an execution witness; only the Boolean result is
    returned to Java. All four RMW operands refer to the same object and field. -/
inductive Access where
  | read (observed : Value)
  | write (value : Value)
  | add (observed delta : Word)
  | bitOr (observed mask : Word)
  | cas (observed expected replacement : Value) (won : Bool)
  deriving DecidableEq

structure Event where
  thread : Nat
  call : Nat
  pc : Nat
  loc : Loc
  access : Access

def Access.old : Access → Option Value
  | .read v | .cas v _ _ _ => some v
  | .add v _ | .bitOr v _ => some (.word v)
  | .write _ => none

def Access.written : Access → Option Value
  | .read _ => none
  | .write v => some v
  | .add v d => some (.word (v+d))
  | .bitOr v m => some (.word (v ||| m))
  | .cas _ _ v won => if won then some v else none

/-- Gaps represent all other actions. Every projected log uses this same clock. -/
structure Trace where
  initial : Loc → Value
  event : Nat → Option Event

def Trace.log (tr : Trace) (l : Loc) : Reuse.Log Value :=
  ⟨tr.initial l, fun t => do
    let e ← tr.event t
    if e.loc = l then e.access.written else none⟩

def Trace.atTime (tr : Trace) (t : Nat) (l : Loc) := Reuse.before (tr.log l) t

/-- JLS last-write consistency and the strong CAS contract, as premises on the input
    events. No cross-field agreement or checkout-generation property is a premise. -/
structure Consistent (tr : Trace) : Prop where
  readFrom : ∀ t e v, tr.event t = some e → e.access.old = some v → Volatile.Reads (tr.log e.loc) t v
  strongCAS : ∀ t e v x y b, tr.event t = some e → e.access = .cas v x y b → (b = true ↔ v = x)

theorem read_value {tr t e v} (ok : Consistent tr) (event : tr.event t = some e)
    (reads : e.access.old = some v) : tr.atTime t e.loc = v :=
  Volatile.observation (ok.readFrom t e v event reads)

theorem update_same {tr : Trace} {t e} (atEvent : tr.event t = some e) :
    tr.atTime (t+1) e.loc = e.access.written.getD (tr.atTime t e.loc) := by
  simp [Trace.atTime, Reuse.before, Trace.log, atEvent]

theorem update_other {tr : Trace} {t e l} (atEvent : tr.event t = some e) (other : e.loc ≠ l) :
    tr.atTime (t+1) l = tr.atTime t l := by
  simp [Trace.atTime, Reuse.before, Trace.log, atEvent,other]

theorem quiet {tr : Trace} {t} (gap : tr.event t = none) (l) :
    tr.atTime (t+1) l = tr.atTime t l := by
  simp [Trace.atTime, Reuse.before, Trace.log,gap]

/-- Uniqueness of the simultaneous reconstruction for every finite prefix,
    even when different cells contain identical 64-bit words. -/
theorem unique_heap (tr : Trace) (heap : Nat → Loc → Value)
    (initial : heap 0 = tr.initial)
    (step : ∀ t l, heap (t+1) l = ((tr.log l).write t).getD (heap t l)) :
    heap = tr.atTime := by
  funext t l
  induction t with
  | zero => rw [initial]; rfl
  | succ t ih => rw [step,ih]; rfl

/-- Interpret successful CAS and additions against the heap of the common prefix. -/
theorem cas_result {tr t e old expected next won} (ok : Consistent tr)
    (evt : tr.event t = some e) (cas : e.access = .cas old expected next won) :
    (won = true ↔ tr.atTime t e.loc = expected) ∧
    tr.atTime (t+1) e.loc = (if won then next else tr.atTime t e.loc) := by
  have seen := read_value ok evt (v:=old) (by simp [cas,Access.old])
  constructor
  · rw [seen]; exact ok.strongCAS t e old expected next won evt cas
  · rw [update_same evt,cas]; cases won <;> rfl

theorem add_result {tr t e old delta} (ok : Consistent tr) (evt : tr.event t = some e)
    (add : e.access = .add old delta) :
    tr.atTime t e.loc = .word old ∧ tr.atTime (t+1) e.loc = .word (old+delta) := by
  exact ⟨read_value ok evt (by simp [add,Access.old]),by rw [update_same evt,add]; rfl⟩

end RefTracker.Bridge.Joint
