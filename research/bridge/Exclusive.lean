import Lean

namespace RefTracker.Bridge

/-- An instruction from this invocation opened an obligation that the same
    invocation has not discharged. Neither a generation nor a ledger is given. -/
def Owed (opens closes : Nat → Option Nat) (id t : Nat) :=
  ∃ a, a < t ∧ opens a = some id ∧ ∀ k, a < k → k < t → closes k ≠ some id

/-- If opening an obligation enters an exclusive state and only a paired
    completion can leave it, every unpaid obligation has the same owner. -/
theorem exclusive (opens closes : Nat → Option Nat) (active : Nat → Prop)
    (opens_state : ∀ t id, opens t = some id → ¬active t ∧ active (t+1))
    (paired : ∀ t id, closes t = some id → Owed opens closes id t)
    (t : Nat) (clean : ∀ k, k < t → ¬(active k ∧ ¬active (k+1) ∧ closes k = none)) :
    ∀ id, Owed opens closes id t → active t ∧ ∀ j, Owed opens closes j t → j = id := by
  induction t with
  | zero => rintro _ ⟨_,lt,_⟩; omega
  | succ t ih =>
    have prev := ih (fun k lt => clean k (by omega))
    have old {i} (p : Owed opens closes i (t+1)) :
        opens t = some i ∨ (Owed opens closes i t ∧ closes t ≠ some i) := by
      obtain ⟨a,lt,step,waiting⟩ := p
      by_cases eq : a = t
      · exact .inl (eq ▸ step)
      · exact .inr ⟨⟨a,by omega,step,fun k lo hi => waiting k lo (by omega)⟩,
          waiting t (by omega) (by omega)⟩
    intro id p
    rcases old p with new | ⟨before,stays⟩
    · have word := opens_state t id new
      refine ⟨word.2,fun j q => ?_⟩
      rcases old q with newJ | ⟨earlier,_⟩
      · exact Option.some.inj (newJ.symm.trans new)
      · have z := (prev j earlier).1
        exact (word.1 z).elim
    · obtain ⟨zero,only⟩ := prev id before
      have none : closes t = none := by
        cases h : closes t with
        | none => rfl
        | some j => exact (stays ((only j (paired t j h)) ▸ h)).elim
      refine ⟨?_,fun j q => ?_⟩
      · apply Classical.byContradiction
        intro nz
        exact clean t (by omega) ⟨zero,nz,none⟩
      · rcases old q with opened | ⟨waiting,_⟩
        · have two := (opens_state t j opened).1
          exact (two zero).elim
        · exact only j waiting

end RefTracker.Bridge
