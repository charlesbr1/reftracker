import PhysicalPins

namespace RefTracker.Bridge

/-- One physical word, one distinguished lookup, and all other lookups on the cell. -/
structure Pins where
  word : BitVec 64
  mine : Bool
  others : Nat
  marked : Bool

namespace Pins

def count (s : Pins) := s.others + (if s.mine then 1 else 0)
def exactWord (s : Pins) := s.word = PhysicalPins.pack s.marked s.count ∧ s.count < PhysicalPins.H

/-- Steps use the actual 64-bit RMW on the left and logical contributions on the right.
    Capacity is the live-thread bound. A lookup releases only its own contribution. -/
inductive Move : Pins → Pins → Prop where
  | enter (s) (free : s.mine = false) (capacity : s.count+1 < PhysicalPins.H) :
    Move s {s with word := s.word+1, mine := true}
  | leave (s) (held : s.mine = true) :
    Move s {s with word := s.word-1, mine := false}
  | otherEnter (s) (capacity : s.count+1 < PhysicalPins.H) :
    Move s {s with word := s.word+1, others := s.others+1}
  | otherLeave (s) (held : 0 < s.others) :
    Move s {s with word := s.word-1, others := s.others-1}
  | mark (s) : Move s {s with word := s.word ||| PhysicalPins.mask, marked := true}

inductive Reach : Pins → Prop where
  | initial : Reach ⟨0,false,0,false⟩
  | step {s t} : Reach s → Move s t → Reach t

private theorem increment (m : Bool) (n : Nat) (cap : n+1 < PhysicalPins.H) :
    PhysicalPins.pack m n + 1 = PhysicalPins.pack m (n+1) := by
  apply BitVec.eq_of_toNat_eq
  rw [PhysicalPins.pin m (p:=n+1) cap (by omega), PhysicalPins.decoded m cap]

private theorem decrement (m : Bool) (n : Nat) (cap : n < PhysicalPins.H) (pos : 0 < n) :
    PhysicalPins.pack m n - 1 = PhysicalPins.pack m (n-1) := by
  apply BitVec.eq_of_toNat_eq
  rw [PhysicalPins.unpin m (p:=n) cap (by omega) pos, PhysicalPins.decoded m (by omega)]

theorem projection {s : Pins} (r : Reach s) : exactWord s := by
  induction r with
  | initial => constructor <;> decide
  | @step s t _ step ih =>
    obtain ⟨word,cap⟩ := ih
    cases step with
    | enter free capacity =>
      have eq := increment s.marked s.count capacity
      simp [exactWord, count, free, word] at *
      exact ⟨eq,capacity⟩
    | leave held =>
      have eq := decrement s.marked s.count cap (by simp [count,held])
      simp [exactWord,count,held,word] at *
      exact ⟨eq,by omega⟩
    | otherEnter capacity =>
      have eq := increment s.marked s.count capacity
      cases h : s.mine <;> simp [exactWord,count,h,word] at * <;> exact ⟨eq,capacity⟩
    | otherLeave held =>
      have eq := decrement s.marked s.count cap (by dsimp [count]; omega)
      cases h : s.mine <;> simp [exactWord,count,h,word] at *
      · exact ⟨eq,by omega⟩
      · rw [show s.others-1+1 = s.others by omega]
        exact ⟨eq,by omega⟩
    | mark =>
      exact ⟨by simpa [word,count] using PhysicalPins.mark s.marked cap, cap⟩

/-- State just before synchronization position t. Other calls may update this cell,
    but only the distinguished pin and unpin instructions change its own contribution. -/
inductive Timeline (enter leave : Nat) : Nat → Pins → Prop where
  | start : Timeline enter leave 0 ⟨0,false,0,false⟩
  | pin {t s} : Timeline enter leave t s → t = enter → s.mine = false →
      (capacity : s.count+1 < PhysicalPins.H) →
      Timeline enter leave (t+1) {s with mine := true, word := s.word+1}
  | unpin {t s} : Timeline enter leave t s → t = leave → s.mine = true →
      Timeline enter leave (t+1) {s with mine := false, word := s.word-1}
  | other {t s u} : Timeline enter leave t s → t ≠ enter → t ≠ leave →
      (step : Move s u ∨ u = s) → u.mine = s.mine → Timeline enter leave (t+1) u

theorem timeline_projection {enter leave t s} (before : enter < leave)
    (history : Timeline enter leave t s) :
    Reach s ∧ s.mine = decide (enter < t ∧ t ≤ leave) := by
  induction history with
  | start => exact ⟨.initial, by simp⟩
  | pin _ atEnter free cap ih =>
    exact ⟨.step ih.1 (.enter _ free cap), by simp [atEnter]; omega⟩
  | unpin _ atLeave held ih =>
    exact ⟨.step ih.1 (.leave _ held), by simp [atLeave]⟩
  | @other t s u _ differentEnter differentLeave step same ih =>
    refine ⟨?_, ?_⟩
    · rcases step with move | rfl
      · exact .step ih.1 move
      · exact ih.1
    · rw [same, ih.2]
      have h : (enter < t ∧ t ≤ leave) ↔ (enter < t+1 ∧ t+1 ≤ leave) := by
        constructor <;> intro h <;> omega
      simp only [propext h]

end Pins
end RefTracker.Bridge
