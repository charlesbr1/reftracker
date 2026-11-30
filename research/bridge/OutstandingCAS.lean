import Synchronization
import Exclusive

namespace RefTracker.Bridge.OutstandingCAS
open Joint

/-- The subtractor that actually exposes zero on this physical cell. -/
def debit (tr : Trace) (cell t : Nat) : Option Nat := do
  let e ← tr.event t
  if e.loc = .rights cell ∧ e.pc = 103 ∧ e.access = .add 2 (-2) then some e.call else none

/-- The dynamic invocation executing its fallback CAS, successful or not. -/
def attempt (tr : Trace) (cell t : Nat) : Option Nat := do
  let e ← tr.event t
  let .cas _ (.word 0) (.word 1) _ := e.access | none
  guard (e.loc == .rights cell && e.pc == 123)
  return e.call

def Pending (tr : Trace) (c id t : Nat) := Owed (debit tr c) (attempt tr c) id t

private theorem subtracts {tr : Trace} (ok : Consistent tr) {c t i}
    (hit : debit tr c t = some i) :
    tr.atTime t (.rights c) = .word 2 ∧ tr.atTime (t+1) (.rights c) = .word 0 := by
  unfold debit at hit
  cases h : tr.event t with
  | none => simp [h] at hit
  | some e =>
    simp only [h, Option.bind_some] at hit
    by_cases m : e.loc = .rights c ∧ e.pc = 103 ∧ e.access = .add 2 (-2)
    · obtain ⟨loc,_,act⟩ := m
      have pair := add_result ok h act
      rw [loc] at pair
      exact pair
    · change (if e.loc = .rights c ∧ e.pc = 103 ∧ e.access = .add 2 (-2) then some e.call else none) = some i at hit
      rw [if_neg m] at hit; contradiction

def ZeroExit (tr : Trace) (c t : Nat) : Prop :=
  tr.atTime t (.rights c) = .word 0 ∧ tr.atTime (t+1) (.rights c) ≠ .word 0 ∧
    attempt tr c t = none

/-- A pending zero CAS is unique and the word is zero until an instruction
    other than a zero CAS takes it out of zero. The argument spans all uses of
    the cell. No checkout interval, generation label or rights ledger is input.
    The pairing premise is local to one invocation of tryRetire. -/
theorem pending_unique {tr : Trace} (ok : Consistent tr) (c : Nat)
    (paired : ∀ t i, attempt tr c t = some i → Pending tr c i t)
    (t : Nat) (clean : ∀ k, k < t → ¬ZeroExit tr c k) :
    ∀ id, Pending tr c id t →
      tr.atTime t (.rights c) = .word 0 ∧ ∀ j, Pending tr c j t → j = id := by
  apply exclusive (debit tr c) (attempt tr c) (fun tick => tr.atTime tick (.rights c) = .word 0) _ paired t clean
  intro k id hit
  obtain ⟨two,zero⟩ := subtracts ok hit
  exact ⟨fun z => by have h := two.symm.trans z; contradiction,zero⟩

/-- A delayed fallback cannot cross a nonzero handback with its debt unpaid
    unless the physical trace already contains a non-CAS transition out of zero. -/
theorem crossing_witness {x : JMM.Execution} (legal : JMM.Legal x) (c : Nat)
    (paired : ∀ t i, attempt (JMM.trace x) c t = some i → Pending (JMM.trace x) c i t)
    {id handback} (owed : Pending (JMM.trace x) c id handback)
    (closed : (JMM.trace x).atTime handback (.rights c) ≠ .word 0) :
    ∃ k, k < handback ∧ ZeroExit (JMM.trace x) c k := by
  apply Classical.byContradiction
  intro no
  exact closed ((pending_unique (JMM.consistent legal) c paired handback
    (fun k before event => no ⟨k,before,event⟩) id owed).1)

#print axioms crossing_witness
end RefTracker.Bridge.OutstandingCAS
