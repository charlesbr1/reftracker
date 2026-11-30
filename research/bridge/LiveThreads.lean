import Lean

namespace RefTracker.Bridge.LiveThreads

/-- Each live thread contributes one distinct positive JDK thread identifier. -/
inductive Valid (limit : Nat) : List Nat → Prop
  | nil : Valid limit []
  | cons {id ids} (positive : 0 < id) (fits : id ≤ limit) (fresh : id ∉ ids)
      (rest : Valid limit ids) : Valid limit (id :: ids)

private def occupied (ids : List Nat) : Nat → Nat
  | 0 => 0
  | n+1 => occupied ids n + (if n+1 ∈ ids then 1 else 0)

private theorem room (ids : List Nat) (n) : occupied ids n ≤ n := by
  induction n with
  | zero => exact Nat.le_refl 0
  | succ n ih => simp only [occupied]; split <;> omega

private theorem insert (id : Nat) (ids : List Nat) (pos : 0 < id) (fresh : id ∉ ids) (n) :
    occupied (id :: ids) n = occupied ids n + (if id ≤ n then 1 else 0) := by
  induction n with
  | zero => simp [occupied,show ¬id ≤ 0 by omega]
  | succ n ih =>
    simp only [occupied,ih,List.mem_cons]
    by_cases eq : n+1 = id
    · subst id; simp [fresh,show ¬n+1 ≤ n by omega]
    · simp only [eq,false_or]
      by_cases inside : id ≤ n
      · simp [inside,show id ≤ n+1 by omega]; omega
      · simp [inside,show ¬id ≤ n+1 by omega]

private theorem counted {limit ids} (v : Valid limit ids) : occupied ids limit = ids.length := by
  induction v with
  | nil =>
    induction limit with
    | zero => rfl
    | succ n ih => simpa [occupied] using ih
  | cons pos fits fresh _ ih => simp [insert _ _ pos fresh, fits, ih]

theorem cardinality {limit ids} (v : Valid limit ids) : ids.length ≤ limit :=
  (counted v) ▸ room ids limit

end RefTracker.Bridge.LiveThreads
