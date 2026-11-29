import Lean

namespace WeakAdmission

/-- One physical cell before/after a closing election. Pass and fail are both
counted at the linearization of the pin FAA. A Java caller suspended between
its FAA and its subsequent test is already classified by its returned value.
checked counts exactly the eligible operations that saw an open admissible
rights word and have not yet executed their credits. -/
structure State where
  eligible : Nat
  rejected : Nat
  checked : Nat
  closed : Bool
  atClose : Nat
  late : Nat

abbrev capacity : Nat := 2147483647
abbrev threads : Nat := 9223372036854775807
/-- Cardinality of a set of distinct positive Java thread identifiers,
enumerated in decreasing order. The set for an incoming probe consists of
the already pinned callers on this cell together with the caller about to
pin. Restricting to such sets is the application of Thread.threadId()'s
positive, unique-during-lifetime contract and absence of nested pin calls. -/
inductive DistinctPositive : Nat → Nat → Prop where
  | empty (limit : Nat) : DistinctPositive limit 0
  | head {limit id count : Nat} (pos : 0 < id) (bounded : id ≤ limit)
      (smaller : DistinctPositive (id-1) count) : DistinctPositive limit (count+1)

theorem cardinality {limit n : Nat} (ids : DistinctPositive limit n) : n ≤ limit := by
  induction ids with
  | empty => omega
  | head _ _ _ ih => omega

theorem caller_fits {n : Nat} (ids : DistinctPositive threads (n+1)) : n < threads := by
  have h := cardinality ids
  omega

def total (s : State) := s.eligible + s.rejected

def good (s : State) :=
  total s ≤ threads ∧ s.eligible ≤ capacity ∧ s.checked ≤ s.eligible ∧
  s.atClose ≤ capacity ∧
  (if s.closed then s.late+s.checked ≤ s.atClose else s.late=0 ∧ s.atClose=0)

inductive Step : State → State → Prop where
  | pass (s) (simultaneous : DistinctPositive threads (total s+1)) (oldLow : total s < capacity) :
      Step s {s with eligible := s.eligible+1}
  | fail (s) (simultaneous : DistinctPositive threads (total s+1)) (oldLow : capacity ≤ total s) :
      Step s {s with rejected := s.rejected+1}
  | unpinPass (s) (free : s.checked < s.eligible) :
      Step s {s with eligible := s.eligible-1}
  | unpinFail (s) (inflight : 0 < s.rejected) :
      Step s {s with rejected := s.rejected-1}
  | checkOpen (s) (notYetChecked : s.checked < s.eligible) (openNow : s.closed=false) :
      Step s {s with checked := s.checked+1}
  | creditOpen (s) (admitted : 0<s.checked) (openNow : s.closed=false) :
      Step s {s with checked := s.checked-1}
  | close (s) (openNow : s.closed=false) :
      Step s {s with closed := true, atClose := s.checked}
  | creditClosed (s) (admitted : 0<s.checked) (ended : s.closed=true) :
      Step s {s with checked := s.checked-1, late := s.late+1}
  /-- In-place reset follows a zero-pin observation after closure. No old
  validated addition can survive that observation. Other callers can pin
  between the observation and reset, but cannot pass the closed-word test.
  A detached cell stays closed; its successor starts independently. -/
  | reopen (s) (noValidated : s.checked = 0) (ended : s.closed=true) :
      Step s {s with closed := false, atClose := 0, late := 0}
  | unchanged (s) : Step s s

inductive Reach : State → Prop where
  | start : Reach ⟨0,0,0,false,0,0⟩
  | next {s t} : Reach s → Step s t → Reach t

theorem preserves {s t} (h : good s) (st : Step s t) : good t := by
  unfold good total at *
  rcases h with ⟨a,b,c,d,e⟩
  cases flag : s.closed <;> cases st <;>
    first | (rename_i ids low; have room := caller_fits ids) | skip
  all_goals simp_all [total,capacity,threads] <;> omega

theorem invariant {s} (r : Reach s) : good s := by
  induction r with
  | start => simp [good, total, threads, capacity]
  | next _ st h => exact preserves h st

/-- A debt to credit the rights word is bounded throughout arbitrary
interleavings of pins, including arbitrarily many rejected entries. -/
theorem active_credit_bound {s} (r : Reach s) : s.checked ≤ capacity := by
  have h := invariant r
  exact Nat.le_trans h.2.2.1 h.2.1

/-- Once detached, only credits validated before closure can modify this
physical counter. Each increases its odd word by two without reading a
different generation. The bound includes all credits still delayed. -/
theorem closed_word {s} (r : Reach s) (ended : s.closed=true) :
    s.late+s.checked ≤ capacity ∧ 2*s.late+1 ≤ 4294967295 := by
  rcases invariant r with ⟨_,_,_,cap,h⟩
  simp [ended] at h
  dsimp [capacity] at *
  omega

#print axioms cardinality
#print axioms invariant
#print axioms active_credit_bound
#print axioms closed_word

end WeakAdmission
