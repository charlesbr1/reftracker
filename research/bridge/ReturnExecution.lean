import Retirement

namespace RefTracker.Bridge.ReturnExecution
open Retirement

/-- The role is relative to the invocation being followed. Commands do not take
    a generation argument. The caller contract determines who may spend a right. -/
inductive Cmd where
  | capture | add (rights : Nat) | revive | mark | nonlast (mine : Bool) | fast (mine : Bool)
  | zero (mine : Bool) | win (mine : Bool) | miss (mine : Bool) | rearm | seal | idle
  | keyless (mine : Bool)
  deriving DecidableEq

def owns (s : State) : Bool → Prop
  | true => ∃ g, s.held = some g
  | false => 0 < s.free

def waiting (s : State) : Bool → Prop
  | true => ∃ g, s.debt = some g
  | false => 0 < s.otherDebts

def enabled (s : State) : Cmd → Prop
  | .capture => 0 < s.free ∧ s.held = none ∧ s.debt = none
  | .add _ => s.closed = false ∧ 0 < rights s
  | .revive => s.closed = false ∧ rights s = 0
  | .mark => s.premark = true
  | .nonlast m => owns s m ∧ 1 < rights s
  | .fast m | .zero m => owns s m ∧ rights s = 1
  | .win m => waiting s m ∧ s.closed = false ∧ rights s = 0
  | .miss m => waiting s m ∧ (s.closed = true ∨ 0 < rights s)
  | .rearm => s.closed = true ∧ s.marked = false
  | .keyless m => owns s m ∧ rights s = 1 ∧ s.marked = false
  | .seal | .idle => True

def finish (s : State) (mine : Bool) :=
  if mine then {s with held := none, closed := true} else {s with free := s.free-1, closed := true}

def reuse (s : State) := {s with generation := s.generation+1, closed := false, free := 1}

def next (s : State) : Cmd → State
  | .capture => {s with free := s.free-1, held := some s.generation}
  | .add k => {s with free := s.free+k}
  | .revive => {s with premark := true}
  | .mark => {s with premark := false, marked := true, free := s.free+1}
  | .nonlast true => {s with held := none}
  | .nonlast false => {s with free := s.free-1}
  | .fast m => finish s m
  | .zero true => {s with held := none, debt := s.held}
  | .zero false => {s with free := s.free-1, otherDebts := s.otherDebts+1}
  | .win true => {s with debt := none, closed := true}
  | .win false => {s with otherDebts := s.otherDebts-1, closed := true}
  | .miss true => {s with debt := none}
  | .miss false => {s with otherDebts := s.otherDebts-1}
  | .rearm => reuse s
  | .keyless m => reuse (finish s m)
  | .seal => {s with marked := true}
  | .idle => s

def state (commands : Nat → Cmd) : Nat → State
  | 0 => initial
  | t+1 => next (state commands t) (commands t)

/-- Other actors can return an unkeyed checkout while this invocation is paused.
    Model this as two ghost transitions with no intervening physical CAS or store. -/
private theorem fast_step {s m} (holder : owns s m) (one : rights s = 1) :
    Step (if m then .mineFast else .other) s (finish s m) := by
  cases m with
  | false => exact .otherFast s holder one
  | true => obtain ⟨g,held⟩ := holder; exact .mineFast s g held one

private theorem reset_step {s} (closed : s.closed = true) (bare : s.marked = false) :
    Step .rearm s (reuse s) := .rearm s closed bare

/-- A continuation contains only the target's zero-producing decrement and other
    callers' actions, up to its own retirement decision. -/
def continuing : Cmd → Bool
  | .capture | .nonlast true | .fast true | .win true | .miss true | .keyless true => false
  | _ => true

private theorem preserved {s cmd} (r : Reach s) (ok : enabled s cmd) : Reach (next s cmd) := by
  cases cmd with
  | capture => exact .next r (.capture s ok.1 ok.2.1 ok.2.2)
  | add k => exact .next r (.credit s k ok.1 ok.2)
  | revive => exact .next r (.revive s ok.1 ok.2)
  | mark => exact .next r (.mark s ok)
  | nonlast m =>
    cases m with
    | false => exact .next r (.otherNonlast s ok.1 ok.2)
    | true => obtain ⟨g,held⟩ := ok.1; exact .next r (.mineNonlast s g held ok.2)
  | fast m => exact .next r (fast_step ok.1 ok.2)
  | zero m =>
    cases m with
    | false => exact .next r (.otherZero s ok.1 ok.2)
    | true =>
      obtain ⟨g,held⟩ := ok.1
      simpa [next,held] using Reach.next r (.mineZero s g held ok.2)
  | win m =>
    cases m with
    | false => exact .next r (.otherWins s ok.1 ok.2.1 ok.2.2)
    | true => obtain ⟨g,debt⟩ := ok.1; exact .next r (.mineWins s g debt ok.2.1 ok.2.2)
  | miss m =>
    cases m with
    | false => exact .next r (.otherLoses s ok.1 ok.2)
    | true => obtain ⟨g,debt⟩ := ok.1; exact .next r (.mineLoses s g debt ok.2)
  | rearm => exact .next r (reset_step ok.1 ok.2)
  | seal => exact .next r (.seal s)
  | idle => exact r
  | keyless m =>
    have ended := Reach.next r (fast_step ok.1 ok.2.1)
    apply Reach.next ended
    exact reset_step (by cases m <;> rfl) (by cases m <;> exact ok.2.2)

private theorem extend {g s cmd} (p : Pending g s) (ok : enabled s cmd) (cont : continuing cmd) :
    Pending g (next s cmd) := by
  cases cmd with
  | capture => contradiction
  | add k => exact .interference p (.credit s k ok.1 ok.2)
  | revive => exact .interference p (.revive s ok.1 ok.2)
  | mark => exact .interference p (.mark s ok)
  | nonlast m =>
    cases m with
    | false => exact .interference p (.otherNonlast s ok.1 ok.2)
    | true => contradiction
  | fast m =>
    cases m with
    | false => exact .interference p (fast_step ok.1 ok.2)
    | true => contradiction
  | zero m =>
    cases m with
    | false => exact .interference p (.otherZero s ok.1 ok.2)
    | true =>
      obtain ⟨h,held⟩ := ok.1
      simpa [next,held] using Pending.fallback p (.mineZero s h held ok.2)
  | win m =>
    cases m with
    | false => exact .interference p (.otherWins s ok.1 ok.2.1 ok.2.2)
    | true => contradiction
  | miss m =>
    cases m with
    | false => exact .interference p (.otherLoses s ok.1 ok.2)
    | true => contradiction
  | rearm => exact .reset p (reset_step ok.1 ok.2)
  | seal => exact .interference p (.seal s)
  | idle => exact p
  | keyless m =>
    cases m with
    | false => exact .reset (.interference p (fast_step ok.1 ok.2.1)) (reset_step rfl ok.2.2)
    | true => contradiction

theorem reachable (cmd : Nat → Cmd) (t : Nat) (ok : ∀ n, n < t → enabled (state cmd n) (cmd n)) :
    Reach (state cmd t) := by
  induction t with
  | zero => exact .start
  | succ n ih => exact preserved (ih (fun j hj => ok j (by omega))) (ok n (by omega))

theorem pending_from_capture (cmd : Nat → Cmd) {start stop : Nat}
    (ok : ∀ n, n < stop → enabled (state cmd n) (cmd n)) (capture : cmd start = .capture) (before : start < stop)
    (during : ∀ n, start < n → n < stop → continuing (cmd n)) :
    Pending (state cmd start).generation (state cmd stop) := by
  induction stop with
  | zero => omega
  | succ n ih =>
    rw [state]
    by_cases eq : start = n
    · subst n
      have e := ok start (by omega)
      rw [capture] at e ⊢
      exact .begin (reachable cmd start (fun j hj => ok j (by omega))) (.capture _ e.1 e.2.1 e.2.2) rfl
    · exact extend (ih (fun j hj => ok j (by omega)) (by omega) (fun j lo hi => during j lo (by omega))) (ok n (by omega)) (during n (by omega) (by omega))

def decisionCmd (pc : Nat) : Cmd :=
  if pc = 54 then .keyless true else if pc = 83 then .fast true else .win true

/-- The no-write return enters a new logical generation with one available right.
    CAS retirement closes the captured generation before a separate rearm or cut. -/
theorem decision_post (cmd : Nat → Cmd) (t pc)
    (ok : enabled (state cmd t) (cmd t)) (site : cmd t = decisionCmd pc) :
    if pc = 54 then (state cmd (t+1)).generation = (state cmd t).generation+1 ∧
      rights (state cmd (t+1)) = 1
    else (state cmd (t+1)).generation = (state cmd t).generation ∧ (state cmd (t+1)).closed = true := by
  rw [state,site,decisionCmd]
  rw [site,decisionCmd] at ok
  by_cases keyless : pc = 54
  · simp only [if_pos keyless] at ok ⊢
    obtain ⟨⟨g,held⟩,one,_⟩ := ok
    simp [rights,size,held] at one
    cases flag : (state cmd t).premark <;> simp_all [next,reuse,finish,rights,size] <;> omega
  · simp only [if_neg keyless] at ok ⊢
    split <;> exact ⟨rfl,rfl⟩

/-- A successful return consumes the generation's sole retirement decision. -/
def wins : Cmd → Bool
  | .keyless _ | .fast _ | .win _ => true
  | _ => false

private def phase (s : State) := 2*s.generation + (if s.closed then 1 else 0)

private theorem phase_le (s : State) (c : Cmd) : phase s ≤ phase (next s c) := by
  cases c <;> (try (rename_i m; cases m)) <;> cases h : s.closed <;> simp [phase,next,reuse,finish,h] <;> omega

private theorem win_phase {s : State} {c : Cmd} (good : Good s) (ok : enabled s c) (win : wins c) :
    phase s = 2*s.generation ∧ phase s < phase (next s c) := by
  have opened : s.closed = false := by
    cases h : s.closed with
    | false => rfl
    | true =>
      have empty := good.closedEmpty h
      cases c <;> simp_all [wins,enabled]
  cases c <;> (try (rename_i m; cases m)) <;> simp_all [wins,phase,next,finish,reuse] <;> omega

private theorem monotone_phase (cs : Nat → Cmd) {i j : Nat} (le : i ≤ j) :
    phase (state cs i) ≤ phase (state cs j) := by
  induction j with
  | zero =>
    have h : i = 0 := by omega
    subst i
    exact Nat.le_refl _
  | succ j ih =>
    by_cases eq : i = j+1
    · subst i; exact Nat.le_refl _
    · exact Nat.le_trans (ih (by omega)) (phase_le _ (cs j))

/-- Across any enabled same-cell history, every pair of distinct winning
    decisions has strictly increasing generations, including no-write returns. -/
theorem distinct_winners (cs : Nat → Cmd) {i j : Nat} (before : i < j)
    (ok : ∀ n, n ≤ j → enabled (state cs n) (cs n)) (wi : wins (cs i)) (wj : wins (cs j)) :
    (state cs i).generation < (state cs j).generation := by
  have atI := win_phase (invariant (reachable cs i (fun n h => ok n (by omega)))) (ok i (by omega)) wi
  have atJ := win_phase (invariant (reachable cs j (fun n h => ok n (by omega)))) (ok j (by omega)) wj
  have middle := monotone_phase cs (show i+1 ≤ j by omega)
  change phase (next (state cs i) (cs i)) ≤ _ at middle
  omega

#print axioms distinct_winners
end RefTracker.Bridge.ReturnExecution
