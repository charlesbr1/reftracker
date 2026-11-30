import Synchronization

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

def Pending (tr : Trace) (c id t : Nat) := ∃ a, a < t ∧ debit tr c a = some id ∧
  ∀ k, a < k → k < t → attempt tr c k ≠ some id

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
  induction t with
  | zero => rintro _ ⟨_,lt,_⟩; omega
  | succ t ih =>
    have prev := ih (fun k lt => clean k (by omega))
    have old {i} (p : Pending tr c i (t+1)) :
        debit tr c t = some i ∨ (Pending tr c i t ∧ attempt tr c t ≠ some i) := by
      obtain ⟨a,lt,step,waiting⟩ := p
      by_cases eq : a = t
      · exact .inl (eq ▸ step)
      · exact .inr ⟨⟨a,by omega,step,fun k lo hi => waiting k lo (by omega)⟩,
          waiting t (by omega) (by omega)⟩
    intro id p
    rcases old p with new | ⟨before,stays⟩
    · have word := subtracts ok new
      refine ⟨word.2,fun j q => ?_⟩
      rcases old q with newJ | ⟨earlier,_⟩
      · exact Option.some.inj (newJ.symm.trans new)
      · have z := (prev j earlier).1
        rw [word.1] at z; contradiction
    · obtain ⟨zero,only⟩ := prev id before
      have none : attempt tr c t = none := by
        cases h : attempt tr c t with
        | none => rfl
        | some j => exact (stays ((only j (paired t j h)) ▸ h)).elim
      refine ⟨?_,fun j q => ?_⟩
      · apply Classical.byContradiction
        intro nz
        exact clean t (by omega) ⟨zero,nz,none⟩
      · rcases old q with opened | ⟨waiting,_⟩
        · have two := (subtracts ok opened).1
          rw [zero] at two; contradiction
        · exact only j waiting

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
