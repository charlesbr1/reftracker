import Lean
namespace RefTracker.Revival

/- One physical cell. Every operation that has consumed 1 -> 0 and has not yet
   attempted its zero CAS owns a ghost token stamped with the generation in
   which it consumed the right. The Java CAS does NOT compare this stamp. -/
structure Cell where
  generation : Nat
  rights : Nat
  closed : Bool
  marked : Bool
  awaitingMark : Nat
  waiters : Nat → Nat

def initial : Cell := ⟨0, 1, false, false, 0, fun _ => 0⟩
def put (f : Nat → Nat) (g v : Nat) (i : Nat) := if i = g then v else f i

/- A successful acquisition at zero really obtains a right. Until its mark
   is installed the holder cannot publish or spend it. Each nonzero debit is
   by an owner of a spendable right. Failed first CAS and reads are stutters.
   Closed speculative admissions add an even bias to the *raw* closed word,
   so neither their additions nor any read-only stale attempt can reopen it. -/
inductive Step : Cell → Cell → Prop where
  | admit (s) (k : Nat) (o : s.closed = false) (h : 0 < s.rights) :
    Step s {s with rights := s.rights+k}
  | revive (s) (o : s.closed = false) (h : s.rights = 0) :
    Step s {s with rights := 1, awaitingMark := 1}
  | mark (s) (h : s.awaitingMark = 1) :
    Step s {s with awaitingMark := 0, marked := true}
  | debit (s) (o : s.closed = false) (h : 1 < s.rights) (owns : s.awaitingMark < s.rights) :
    Step s {s with rights := s.rights-1}
  | fastLast (s) (o : s.closed = false) (h : s.rights = 1) (owns : s.awaitingMark < s.rights) :
    Step s {s with closed := true, rights := 0}
  | exposeZero (s) (o : s.closed = false) (h : s.rights = 1) (owns : s.awaitingMark < s.rights) :
    Step s {s with rights := 0, waiters := put s.waiters s.generation (s.waiters s.generation+1)}
  | zeroWins (s) (g : Nat) (token : 0 < s.waiters g) (o : s.closed = false) (h : s.rights = 0) :
    Step s {s with closed := true, waiters := put s.waiters g (s.waiters g-1)}
  | zeroLoses (s) (g : Nat) (token : 0 < s.waiters g) (other : s.closed = true ∨ 0 < s.rights) :
    Step s {s with waiters := put s.waiters g (s.waiters g-1)}
  /- Only an unmarked cell may be rearmed in place. We allow this even if a
     pin would force detachment, conservatively overapproximating Java.
     Detachment stops this physical cell permanently (zeroLoses/stutter only).
     Its fresh successor starts an independent path from initial. -/
  | rearm (s) (ended : s.closed = true) (m : s.marked = false) :
    Step s {s with generation := s.generation+1, closed := false, rights := 1}
  | stutter (s) : Step s s

structure Good (s : Cell) : Prop where
  pending : s.awaitingMark ≤ s.rights
  closedEmpty : s.closed = true → s.rights = 0
  same : ∀ g, g ≠ s.generation → s.waiters g = 0
  one : s.marked = false → s.waiters s.generation ≤ 1
  noneLive : s.marked = false → s.awaitingMark = 0 →
    (s.closed = true ∨ 0 < s.rights) → s.waiters s.generation = 0

private theorem owner {s} (ok : Good s) {g} (token : 0 < s.waiters g) : g = s.generation := by
  by_cases eq : g = s.generation
  · exact eq
  · have hz := ok.same g eq
    omega

private theorem preserves {s t} (ok : Good s) (op : Step s t) : Good t := by
  cases op with
  | stutter => exact ok
  | admit k o h =>
    refine ⟨by dsimp; have := ok.pending; omega, by simp [o], ok.same, ok.one, ?_⟩
    intro m p _
    exact ok.noneLive m p (Or.inr h)
  | revive o h =>
    exact ⟨by simp, by simp [o], ok.same, ok.one, by simp⟩
  | mark h =>
    exact ⟨Nat.zero_le _, ok.closedEmpty, ok.same, by simp, by simp⟩
  | debit o h owns =>
    refine ⟨by dsimp; omega, by simp [o], ok.same, ok.one, ?_⟩
    intro m p _
    exact ok.noneLive m p (Or.inr (by omega))
  | fastLast o h owns =>
    have p : s.awaitingMark = 0 := by omega
    exact ⟨by simp [p], by simp, ok.same, ok.one, fun m _ _ => ok.noneLive m p (Or.inr (by omega))⟩
  | exposeZero o h owns =>
    have p : s.awaitingMark = 0 := by omega
    refine ⟨by simp [p], by simp [o], ?_, ?_, by simp [o]⟩
    · intro g gn
      simpa [put,gn] using ok.same g gn
    · intro m
      simp [put,ok.noneLive m p (Or.inr (by omega))]
  | zeroWins g token o h =>
    have eq := owner ok token
    subst g
    refine ⟨ok.pending, by simp [h], ?_, ?_, ?_⟩
    · intro i diff
      simpa [put,diff] using ok.same i diff
    · intro m
      dsimp [put]; simp
      have := ok.one m
      omega
    · intro m _ _
      simp [put]
      have := ok.one m
      omega
  | zeroLoses g token other =>
    have eq := owner ok token
    subst g
    refine ⟨ok.pending, ok.closedEmpty, ?_, ?_, ?_⟩
    · intro i diff
      simpa [put,diff] using ok.same i diff
    · intro m
      dsimp [put]; simp
      have := ok.one m
      omega
    · intro m _ _
      simp [put]
      have := ok.one m
      omega
  | rearm ended m =>
    have e := ok.closedEmpty ended
    have p := ok.pending
    have no : ∀ i, s.waiters i = 0 := by
      intro i
      by_cases eq : i=s.generation
      · subst i; exact ok.noneLive m (by omega) (Or.inl ended)
      · exact ok.same i eq
    exact ⟨by dsimp; omega, by simp, fun i _ => no i, by simp [no], fun _ _ _ => no _⟩

inductive Reach : Cell → Prop where
  | first : Reach initial
  | next {s t} : Reach s → Step s t → Reach t

theorem invariant {s} (r : Reach s) : Good s := by
  induction r with
  | first => constructor <;> simp [initial]
  | next _ step ih => exact preserves ih step

/- Technically stronger than just safety of a successful CAS: even if an old
   CAS has not been attempted, its cell cannot have been reused in place. -/
theorem outstanding_zero_belongs_to_checkout {s} (r : Reach s) {g}
    (t : 0 < s.waiters g) : g = s.generation :=
  owner (invariant r) t

theorem rearm_has_no_unfinished_zero_CAS {s} (r : Reach s) (closed : s.closed = true)
    (unmarked : s.marked = false) (g : Nat) : s.waiters g = 0 := by
  have ok := invariant r
  by_cases eq : g=s.generation
  · subst g
    have p := ok.pending
    have e := ok.closedEmpty closed
    exact ok.noneLive unmarked (by omega) (Or.inl closed)
  · exact ok.same g eq

theorem premark_holder_prevents_zero {s} (r : Reach s)
    (w : s.awaitingMark = 1) : 0 < s.rights ∧ s.closed = false := by
  have ok := invariant r
  have p := ok.pending
  constructor
  · omega
  · cases closed : s.closed with
    | false => rfl
    | true => have e := ok.closedEmpty closed; omega

#print axioms invariant
#print axioms outstanding_zero_belongs_to_checkout
#print axioms rearm_has_no_unfinished_zero_CAS
#print axioms premark_holder_prevents_zero
end RefTracker.Revival
