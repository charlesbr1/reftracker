import JointHistory
import OwnedCounter

namespace RefTracker.Bridge.Retirement

/-- Track any one return invocation. Capturing a right only changes its ghost owner.
    Every other caller spends its own right out of free. A revived right is private
    until its owner publishes the sticky mark. -/
structure State where
  generation : Nat
  free : Nat
  held : Option Nat
  debt : Option Nat
  otherDebts : Nat
  premark : Bool
  marked : Bool
  closed : Bool

def initial : State := ⟨0,1,none,none,0,false,false,false⟩

def size (x : Option Nat) : Nat := if x.isSome then 1 else 0
def rights (s : State) := s.free + size s.held + (if s.premark then 1 else 0)
def debts (s : State) := s.otherDebts + size s.debt

/-- These are changes to a single cell. Capturing, exposing zero, attempting the
    zero CAS and rearming are distinct steps. No CAS compares generation numbers. -/
inductive Kind where
  | capture | other | mineNonlast | mineFast | mineZero | mineWins | mineLoses | rearm
  deriving DecidableEq

inductive Step : Kind → State → State → Prop where
  | capture (s) (avail : 0 < s.free) (empty : s.held = none) (noDebt : s.debt = none) :
      Step .capture s {s with free := s.free-1, held := some s.generation}
  | credit (s) (k : Nat) (opened : s.closed = false) (positive : 0 < rights s) :
      Step .other s {s with free := s.free+k}
  | revive (s) (opened : s.closed = false) (empty : rights s = 0) :
      Step .other s {s with premark := true}
  | mark (s) (owns : s.premark = true) :
      Step .other s {s with premark := false, marked := true, free := s.free+1}
  | mineNonlast (s g) (owner : s.held = some g) (more : 1 < rights s) :
      Step .mineNonlast s {s with held := none}
  | otherNonlast (s) (owner : 0 < s.free) (more : 1 < rights s) :
      Step .other s {s with free := s.free-1}
  | mineFast (s g) (owner : s.held = some g) (last : rights s = 1) :
      Step .mineFast s {s with held := none, closed := true}
  | otherFast (s) (owner : 0 < s.free) (last : rights s = 1) :
      Step .other s {s with free := s.free-1, closed := true}
  | mineZero (s g) (owner : s.held = some g) (last : rights s = 1) :
      Step .mineZero s {s with held := none, debt := some g}
  | otherZero (s) (owner : 0 < s.free) (last : rights s = 1) :
      Step .other s {s with free := s.free-1, otherDebts := s.otherDebts+1}
  | mineWins (s g) (pending : s.debt = some g) (opened : s.closed = false) (zero : rights s = 0) :
      Step .mineWins s {s with debt := none, closed := true}
  | otherWins (s) (pending : 0 < s.otherDebts) (opened : s.closed = false) (zero : rights s = 0) :
      Step .other s {s with otherDebts := s.otherDebts-1, closed := true}
  | mineLoses (s g) (pending : s.debt = some g) (fails : s.closed = true ∨ 0 < rights s) :
      Step .mineLoses s {s with debt := none}
  | otherLoses (s) (pending : 0 < s.otherDebts) (fails : s.closed = true ∨ 0 < rights s) :
      Step .other s {s with otherDebts := s.otherDebts-1}
  | rearm (s) (ended : s.closed = true) (unmarked : s.marked = false) :
      Step .rearm s {s with generation := s.generation+1, closed := false, free := 1}
  | seal (s) : Step .other s {s with marked := true}
  | unchanged (s) : Step .other s s

structure Good (s : State) : Prop where
  closedEmpty : s.closed = true → rights s = 0
  heldOrigin : ∀ g, s.held = some g → g = s.generation
  debtOrigin : ∀ g, s.debt = some g → g = s.generation
  disjoint : s.held = none ∨ s.debt = none
  single : s.marked = false → debts s ≤ 1
  spent : s.marked = false → s.premark = false → (s.closed = true ∨ 0 < rights s) → debts s = 0

set_option maxHeartbeats 4000000 in
private theorem preserved {kind s u} (good : Good s) (change : Step kind s u) : Good u := by
  rcases good with ⟨closed,held,debt,disjoint,single,spent⟩
  have alternatives : s.marked = true ∨ s.premark = true ∨
      (s.closed = false ∧ rights s = 0) ∨ debts s = 0 := by
    cases m : s.marked <;> cases p : s.premark <;> simp [m,p]
    by_cases q : s.closed = false ∧ rights s = 0
    · exact Or.inl q
    · apply Or.inr
      apply spent m p
      cases c : s.closed <;> simp_all <;> omega
  cases change <;> constructor <;>
    simp_all [rights, debts, size] <;>
    (first | omega | assumption | (intros; subst_vars; simp_all [rights,debts,size]; done) | skip)
  all_goals
    first
    | (cases hs : s.held <;> cases ds : s.debt <;> cases ps : s.premark <;> cases ms : s.marked <;>
       cases cs : s.closed <;> simp_all [hs,ds,ps,ms,cs,rights,debts,size] <;> omega)
    | (intros; subst_vars; cases hs : s.held <;> cases ds : s.debt <;> cases ps : s.premark <;>
       cases ms : s.marked <;> cases cs : s.closed <;> simp_all [hs,ds,ps,ms,cs,rights,debts,size] <;> omega)

inductive Reach : State → Prop where
  | start : Reach initial
  | next {kind s u} : Reach s → Step kind s u → Reach u

theorem invariant {s} (r : Reach s) : Good s := by
  induction r with
  | start => constructor <;> simp [initial,rights,debts,size]
  | next _ change ih => exact preserved ih change

theorem fast_origin {s g} (r : Reach s) (held : s.held = some g) :
    g = s.generation := (invariant r).heldOrigin g held

theorem slow_origin {s g} (r : Reach s) (debt : s.debt = some g) :
    g = s.generation := (invariant r).debtOrigin g debt

/-- Trace one return after it captures its owned right. It can cross other
    callers' steps and attempt the fallback exactly when it spends its last right. -/
inductive Pending (origin : Nat) : State → Prop where
  | begin {s u} (r : Reach s) (op : Step .capture s u) (stamp : origin = s.generation) : Pending origin u
  | interference {s u} : Pending origin s → Step .other s u → Pending origin u
  | fallback {s u} : Pending origin s → Step .mineZero s u → Pending origin u
  | reset {s u} : Pending origin s → Step .rearm s u → Pending origin u

private theorem captured {g s} (p : Pending g s) :
    Reach s ∧ (s.held = some g ∨ s.debt = some g) := by
  induction p with
  | begin r op stamp =>
    refine ⟨.next r op,?_⟩
    cases op; exact Or.inl (congrArg some stamp.symm)
  | interference _ op ih =>
    refine ⟨.next ih.1 op,?_⟩
    cases op <;> exact ih.2
  | reset _ op ih =>
    refine ⟨.next ih.1 op,?_⟩
    cases op; exact ih.2
  | fallback _ op ih =>
    refine ⟨.next ih.1 op,?_⟩
    cases op with
    | mineZero s old owner last =>
      have disj := (invariant ih.1).disjoint
      rcases ih.2 with held | debt
      · exact Or.inr (owner.symm.trans held)
      · simp [owner,debt] at disj

theorem pending_origin {g s} (p : Pending g s) : g = s.generation := by
  obtain ⟨r,cert⟩ := captured p
  exact cert.elim (fast_origin r) (slow_origin r)

#print axioms pending_origin
end RefTracker.Bridge.Retirement
