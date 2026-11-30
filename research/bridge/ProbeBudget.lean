import Pins
import JointHistory

namespace RefTracker.Bridge.Budget

set_option maxRecDepth 4096

abbrev limit : Nat := 4611686018427387904
abbrev threads : Nat := 9223372036854775807

/-- One physical cell, for its entire lifetime. A charged but abandoned pin
    stays in others. An abandoned ticket can stay in ready indefinitely. -/
structure Slots where
  mine : Bool
  others : Nat
  marked : Bool

def Slots.count (p : Slots) := p.others + (if p.mine then 1 else 0)
def Slots.word (p : Slots) := PhysicalPins.pack p.marked p.count

structure State where
  issued : Nat
  pending : Nat
  ready : Nat
  pins : Slots

def initial : State := ⟨0,0,0,⟨false,0,false⟩⟩
abbrev bits (n : Nat) := BitVec.ofNat 64 n
def valid (w : BitVec 64) := 0 ≤ w.toInt ∧ w.toInt < (limit : Int)

instance (w : BitVec 64) : Decidable (valid w) := inferInstanceAs (Decidable (_ ∧ _))

theorem valid_iff (w : BitVec 64) : valid w ↔ w.toNat < limit := by
  have h := w.isLt
  rw [valid, BitVec.toInt_eq_toNat_cond]
  split <;> dsimp [limit] at * <;> omega

inductive Kind where
  | check | abandon | ticket | ownPin | ownReturn | otherPin | otherReturn | seal | skip
  deriving DecidableEq

def allowed (k : Kind) (s : State) : Prop := match k with
  | .check => s.issued < limit ∧ s.pending + 1 ≤ threads
  | .abandon | .ticket => 0 < s.pending
  | .ownPin => 0 < s.ready ∧ s.pins.mine = false
  | .ownReturn => s.pins.mine = true
  | .otherPin => 0 < s.ready
  | .otherReturn => 0 < s.pins.others
  | .seal | .skip => True

def advance (k : Kind) (s : State) : State := match k with
  | .check => {s with pending := s.pending+1}
  | .abandon => {s with pending := s.pending-1}
  | .ticket => {s with issued := s.issued+1, pending := s.pending-1, ready := s.ready + (if s.issued < limit then 1 else 0)}
  | .ownPin => {s with ready := s.ready-1, pins := {s.pins with mine := true}}
  | .ownReturn => {s with pins := {s.pins with mine := false}}
  | .otherPin => {s with ready := s.ready-1, pins := {s.pins with others := s.pins.others+1}}
  | .otherReturn => {s with pins := {s.pins with others := s.pins.others-1}}
  | .seal => {s with pins := {s.pins with marked := true}}
  | .skip => s

structure Good (s : State) : Prop where
  reserve : s.issued + s.pending ≤ limit-1+threads
  lifetime : s.ready + s.pins.count ≤ min limit s.issued

theorem issued_exact {s} (good : Good s) : (bits s.issued).toNat = s.issued := by
  have h := good.reserve
  exact Nat.mod_eq_of_lt (by dsimp [limit,threads] at h; omega)

theorem gate_exact {s} (good : Good s) : valid (bits s.issued) ↔ s.issued < limit := by
  rw [valid_iff, issued_exact good]

theorem increment_exact {s} (good : Good s) (p : 0 < s.pending) :
    ((bits s.issued) + 1).toNat = s.issued+1 := by
  rw [BitVec.toNat_add,issued_exact good]
  change (s.issued+1) % (2^64) = _
  have h := good.reserve
  exact Nat.mod_eq_of_lt (by dsimp [limit,threads] at h; omega)

theorem startGood : Good initial := ⟨by decide,by decide⟩

private theorem preserves_check {s} (g : Good s) (st : allowed .check s) : Good (advance .check s) := by
  have res := g.reserve
  have budget := g.lifetime
  obtain ⟨small,live⟩ := st
  exact ⟨by change s.issued + (s.pending+1) ≤ _; omega,budget⟩

private theorem preserves_abandon {s} (g : Good s) (_st : allowed .abandon s) : Good (advance .abandon s) := by
  have res := g.reserve
  have budget := g.lifetime
  exact ⟨by change s.issued + (s.pending-1) ≤ _; omega,budget⟩

private theorem preserves_ticket {s} (g : Good s) (st : allowed .ticket s) : Good (advance .ticket s) := by
  have res := g.reserve
  have budget := g.lifetime
  have room : s.ready + s.pins.count ≤ limit := Nat.le_trans budget (Nat.min_le_left _ _)
  have used : s.ready + s.pins.count ≤ s.issued := Nat.le_trans budget (Nat.min_le_right _ _)
  change 0 < s.pending at st
  refine ⟨by change s.issued+1 + (s.pending-1) ≤ _; omega,?_⟩
  change s.ready + (if s.issued < limit then 1 else 0) + s.pins.count ≤ min limit (s.issued+1)
  split <;> rename_i h
  · exact Nat.le_min.mpr ⟨by omega,by omega⟩
  · exact Nat.le_min.mpr ⟨by omega,by omega⟩

private theorem preserves_ownPin {s} (g : Good s) (st : allowed .ownPin s) : Good (advance .ownPin s) := by
  have res := g.reserve
  have budget := g.lifetime
  simp only [advance]
  obtain ⟨ticket,free⟩ := st
  refine ⟨res,?_⟩
  simp only [Slots.count, free, Bool.false_eq_true, ↓reduceIte] at budget ⊢
  change s.ready-1 + (s.pins.others+1) ≤ min limit s.issued; omega

private theorem preserves_ownReturn {s} (g : Good s) (_st : allowed .ownReturn s) : Good (advance .ownReturn s) := by
  have down : (advance .ownReturn s).pins.count ≤ s.pins.count := by
    change s.pins.others + 0 ≤ s.pins.others + (if s.pins.mine then 1 else 0)
    omega
  exact ⟨g.reserve,Nat.le_trans (Nat.add_le_add_left down s.ready) g.lifetime⟩

private theorem preserves_otherPin {s} (g : Good s) (st : allowed .otherPin s) : Good (advance .otherPin s) := by
  have res := g.reserve
  have budget := g.lifetime
  simp only [advance]
  change 0 < s.ready at st
  refine ⟨res,?_⟩
  change s.ready-1 + (s.pins.others+1 + (if s.pins.mine then 1 else 0)) ≤ min limit s.issued
  unfold Slots.count at budget; omega

private theorem preserves_otherReturn {s} (g : Good s) (_st : allowed .otherReturn s) : Good (advance .otherReturn s) := by
  have down : (advance .otherReturn s).pins.count ≤ s.pins.count :=
    Nat.add_le_add_right (Nat.sub_le s.pins.others 1) (if s.pins.mine then 1 else 0)
  exact ⟨g.reserve,Nat.le_trans (Nat.add_le_add_left down s.ready) g.lifetime⟩

private theorem preserves_seal {s} (g : Good s) (_st : allowed .seal s) : Good (advance .seal s) := by
  exact ⟨g.reserve,g.lifetime⟩

private theorem preserves_skip {s} (g : Good s) (_st : allowed .skip s) : Good (advance .skip s) := by
  exact g

private theorem preserved (k) {s} (g : Good s) (st : allowed k s) : Good (advance k s) := by
  cases k with
  | check => exact preserves_check g st
  | abandon => exact preserves_abandon g st
  | ticket => exact preserves_ticket g st
  | ownPin => exact preserves_ownPin g st
  | ownReturn => exact preserves_ownReturn g st
  | otherPin => exact preserves_otherPin g st
  | otherReturn => exact preserves_otherReturn g st
  | seal => exact preserves_seal g st
  | skip => exact preserves_skip g st

/-- The chosen call owns its two pin sites. Other calls, including interrupted
    cleanups, can take any number of steps before or after either site. -/
structure History (enter leave : Nat) where
  state : Nat → State
  kind : Nat → Kind
  start : state 0 = initial
  legal : ∀ t, allowed (kind t) (state t)
  steps : ∀ t, state (t+1) = advance (kind t) (state t)
  pin : kind enter = .ownPin
  onlyUnpin : ∀ t, kind t = .ownReturn → t = leave

theorem good_at {a b} (h : History a b) (t) : Good (h.state t) := by
  induction t with
  | zero => rw [h.start]; exact startGood
  | succ n ih => rw [h.steps]; exact preserved _ ih (h.legal n)

private theorem keeps (k) (s) (on : s.pins.mine = true) (no : k ≠ .ownReturn) :
    (advance k s).pins.mine = true := by
  cases k <;> simp_all only [advance,not_true_eq_false] <;> contradiction

theorem active {a b t} (h : History a b) (lo : a < t) (hi : t ≤ b) : (h.state t).pins.mine = true := by
  induction t with
  | zero => omega
  | succ n ih =>
    rw [h.steps]
    by_cases eq : a = n
    · subst n; rw [h.pin]; rfl
    · exact keeps _ _ (ih (by omega) (by omega)) (fun e => by have := h.onlyUnpin n e; omega)

theorem protected_word {a b t} (h : History a b) (lo : a < t) (hi : t ≤ b) :
    (h.state t).pins.word ≠ 0 := by
  have within := Nat.le_trans (good_at h t).lifetime (Nat.min_le_left _ _)
  have gap : limit < PhysicalPins.H := by decide
  have bound : (h.state t).pins.count < PhysicalPins.H := by omega
  intro zero
  unfold Slots.word at zero
  have empty := ((PhysicalPins.zero_test _ bound).mp (congrArg BitVec.toNat zero)).2
  simp [Slots.count,active h lo hi] at empty

#print axioms protected_word
end RefTracker.Bridge.Budget
