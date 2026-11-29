import Lean

namespace RefTracker.Reuse

/-- Projection of a Java synchronization order onto the writes of one volatile field. -/
structure Log (α : Type) where
  initial : α
  write : Nat → Option α

def before (l : Log α) : Nat → α
  | 0 => l.initial
  | n+1 => (l.write n).getD (before l n)

theorem stable (l : Log α) (p : α → Prop) {a b : Nat}
    (range : a ≤ b) (atStart : p (before l a))
    (writes : ∀ t v, a ≤ t → t < b → l.write t = some v → p v) : p (before l b) := by
  induction b with
  | zero => have h : a = 0 := by omega
            simpa [h] using atStart
  | succ n ih =>
    by_cases h : a = n+1
    · simpa [h] using atStart
    · have hn : a ≤ n := by omega
      cases w : l.write n with
      | none =>
        simpa [before,w] using ih hn (fun t v ha ht hw => writes t v ha (by omega) hw)
      | some v => simpa [before,w] using writes n v hn (by omega) w

/-- On a physical cell before its retirement decision, every probe that can still pin
    has already installed or observed the spare. Strong duplications and drops can
    proceed independently of it. A loser of standby CAS has seen the published
    winner on a still-current cell. A physically detached cell is never rearmed. -/
structure Prep where
  ready : Bool
  prepared : Nat     -- before the pin increment
  probes : Nat       -- includes attempts about to reject at the admission limit
  revived : Bool

def empty : Prep := ⟨false,0,0,false⟩
def guarded (s : Prep) : Prop := s.ready = false →
  s.prepared = 0 ∧ s.probes = 0 ∧ s.revived = false

inductive Op : Prep → Prep → Prop where
  | install (s) : Op s {s with ready := true}
  | pass (s) (ok : s.ready = true) : Op s {s with prepared := s.prepared+1}
  | pin (s) (ok : s.prepared > 0) :
    Op s {s with prepared := s.prepared-1, probes := s.probes+1}
  | mark (s) (ok : s.probes > 0) : Op s {s with revived := true}
  | unpin (s) (ok : s.probes > 0) : Op s {s with probes := s.probes-1}
  | unchanged (s) : Op s s

inductive Reach : Prep → Prop where
  | start : Reach empty
  | step {s t} : Reach s → Op s t → Reach t

theorem guarded_reachable {s} (r : Reach s) : guarded s := by
  induction r with
  | start => simp [guarded,empty]
  | @step s t _ o ih =>
    cases state : s.ready <;> cases o <;> simp_all [guarded] <;> omega

theorem detached_has_successor {s} (r : Reach s)
    (needed : 0 < s.probes ∨ s.revived = true) : s.ready = true := by
  have g := guarded_reachable r
  cases h : s.ready <;> simp_all [guarded] <;> omega

/-- A validated old probe cannot apply its FAA to a later checkout on a cell reused
    in place. 'book' is the accounting projection of the actual packed pin word
    (other probes + this particular probe + sticky bit). Threads hold their pin
    from the atomic increment through the read/modify/write, until their finally. -/
theorem weak_before_in_place_rearm {Id : Type} (ids : Log (Option Id)) (old : Id)
    (pin check add unpin clear sample rearm others : Nat) (revived : Bool)
    (word : BitVec 64)
    (program : pin < check ∧ check < add ∧ add < unpin ∧ clear < sample ∧ sample < rearm)
    (differentEvents : check ≠ clear)
    (hide : ids.write clear = some none)
    (fresh : ∀ t v, clear < t → t < check → ids.write t = some v → v ≠ some old)
    (valid : before ids check = some old)
    (book : word.toNat = (if revived then 2^63 else 0) + others
                                 + (if pin < sample ∧ sample < unpin then 1 else 0))
    (reuse : word = 0) : add < rearm := by
  have oldFirst : check < clear := by
    by_cases h : check < clear
    · exact h
    have initial : before ids (clear+1) ≠ some old := by simp [before,hide]
    have forbid := stable ids (fun v => v ≠ some old) (a := clear+1) (b := check)
      (by omega) initial (fun t v ha hb hw => fresh t v (by omega) hb hw)
    exact (forbid valid).elim
  by_cases h : add < rearm
  · exact h
  have active : pin < sample ∧ sample < unpin := by omega
  simp [reuse,active] at book

#print axioms detached_has_successor
#print axioms weak_before_in_place_rearm
end RefTracker.Reuse
