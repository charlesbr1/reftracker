import ProbeBudget

namespace RefTracker.Bridge.Budget

inductive Op where | none | plus | minus | mark

def pinOp : Kind → Op
  | .ownPin | .otherPin => .plus
  | .ownReturn | .otherReturn => .minus
  | .seal => .mark
  | _ => .none

def applyWord (w : Joint.Word) : Op → Joint.Word
  | .none => w
  | .plus => w+1
  | .minus => w-1
  | .mark => w ||| PhysicalPins.mask

/-- Attach the projected event to the actual receiver and operation in one
    synchronization order. Reads and operations on other fields leave it alone. -/
def Row (tr : Joint.Trace) (loc : Joint.Loc) (t : Nat) (op : Op) : Prop :=
  match op with
  | .none => (tr.log loc).write t = none
  | .plus | .minus | .mark => ∃ e w, tr.event t = some e ∧ e.loc = loc ∧ e.access =
      (match op with
       | .plus => .add w 1
       | .minus => .add w (-1)
       | _ => .bitOr w PhysicalPins.mask)

theorem row_step {tr loc t w op} (ok : Joint.Consistent tr) (r : Row tr loc t op)
    (prev : tr.atTime t loc = .word w) :
    tr.atTime (t+1) loc = .word (applyWord w op) := by
  cases op with
  | none => change ((tr.log loc).write t).getD _ = _; rw [r]; exact prev
  | plus | minus | mark =>
    obtain ⟨e,v,evt,l,act⟩ := r
    have old := Joint.read_value ok evt (v:=.word v) (by simp [act,Joint.Access.old])
    rw [l,prev] at old
    have eq := Joint.Value.word.inj old
    subst v
    rw [←l,Joint.update_same evt,act]
    first | rfl | simp [Joint.Access.written,applyWord,BitVec.sub_eq_add_neg]

private theorem counter_step (k) (s : State) (g : Good s) (legal : allowed k s) :
    (advance k s).pins.word = applyWord s.pins.word (pinOp k) := by
  have room := Nat.le_trans g.lifetime (Nat.min_le_left _ _)
  have gap : limit + 1 < PhysicalPins.H := by decide
  have cap : s.pins.count+1 < PhysicalPins.H := by omega
  have fits : s.pins.count < PhysicalPins.H := by omega
  cases k with
  | check | abandon | ticket | skip => rfl
  | ownPin =>
    obtain ⟨_,free⟩ := legal
    have count : (advance .ownPin s).pins.count = s.pins.count+1 := by simp [advance,Slots.count,free]
    change PhysicalPins.pack s.pins.marked _ = _
    rw [count]; exact (PhysicalPins.increment _ _ cap).symm
  | otherPin =>
    have count : (advance .otherPin s).pins.count = s.pins.count+1 := by
      cases h : s.pins.mine <;> simp [advance,Slots.count,h]
    change PhysicalPins.pack s.pins.marked _ = _
    rw [count]; exact (PhysicalPins.increment _ _ cap).symm
  | ownReturn =>
    change s.pins.mine = true at legal
    have count : (advance .ownReturn s).pins.count = s.pins.count-1 := by simp [advance,Slots.count,legal]
    have present : s.pins.count > 0 := by simp [Slots.count,legal]
    change PhysicalPins.pack s.pins.marked (advance .ownReturn s).pins.count = _
    rw [count]; exact (PhysicalPins.decrement _ _ fits present).symm
  | otherReturn =>
    change 0 < s.pins.others at legal
    have count : (advance .otherReturn s).pins.count = s.pins.count-1 := by
      cases h : s.pins.mine <;> simp [advance,Slots.count,h] <;> omega
    have present : s.pins.count > 0 := by unfold Slots.count; omega
    change PhysicalPins.pack s.pins.marked (advance .otherReturn s).pins.count = _
    rw [count]; exact (PhysicalPins.decrement _ _ fits present).symm
  | seal => exact (PhysicalPins.mark s.pins.marked fits).symm

theorem physical {a b} (h : History a b) (tr : Joint.Trace) (ok : Joint.Consistent tr) (c : Nat)
    (init : tr.initial (.pins c) = .word 0)
    (rows : ∀ t, Row tr (.pins c) t (pinOp (h.kind t))) (t) :
    tr.atTime t (.pins c) = .word (h.state t).pins.word := by
  induction t with
  | zero => rw [h.start]; exact init
  | succ n ih =>
    rw [h.steps]
    have next := row_step ok (rows n) ih
    rw [counter_step _ _ (good_at h n) (h.legal n)]
    exact next

/-- The ticket FAA is the only write to starts. Concurrent prechecks may
    overshoot the limit, but every finite physical word still decodes exactly. -/
theorem ticket_word {a b} (h : History a b) (tr : Joint.Trace) (ok : Joint.Consistent tr) (c : Nat)
    (init : tr.initial (.starts c) = .word 0)
    (rows : ∀ t, Row tr (.starts c) t (if h.kind t = .ticket then .plus else .none)) (t) :
    tr.atTime t (.starts c) = .word (bits (h.state t).issued) ∧
    (bits (h.state t).issued).toNat = (h.state t).issued := by
  refine ⟨?_,issued_exact (good_at h t)⟩
  induction t with
  | zero => rw [h.start]; exact init
  | succ n ih =>
    have next := row_step ok (rows n) ih
    rw [h.steps]
    cases k : h.kind n <;> simp [k,advance,applyWord] at next ⊢ <;> try exact next
    rw [next]
    apply congrArg Joint.Value.word
    apply BitVec.eq_of_toNat_eq
    have pend := h.legal n
    rw [k] at pend
    have after := issued_exact (good_at h (n+1))
    rw [h.steps n,k] at after
    exact (increment_exact (good_at h n) pend).trans after.symm

theorem protected_sample {a b t} (h : History a b) (tr : Joint.Trace) (ok : Joint.Consistent tr)
    (c : Nat) (init : tr.initial (.pins c) = .word 0)
    (rows : ∀ n, Row tr (.pins c) n (pinOp (h.kind n)))
    (lo : a < t) (hi : t ≤ b) :
    tr.atTime t (.pins c) ≠ .word 0 := by
  rw [physical h tr ok c init rows t]
  exact fun eq => protected_word h lo hi (Joint.Value.word.inj eq)

end RefTracker.Bridge.Budget
