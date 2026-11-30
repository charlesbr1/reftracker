import Refinement

namespace RefTracker.Bridge.KeyOrigin
open Joint
open CheckoutKey (Key)

/-- Identity of the most recent write before this tick, even when several
    checkouts have published equal values. No invocation or loan labels enter. -/
def lastWrite (l : Reuse.Log α) : Nat → Option Nat
  | 0 => none
  | t+1 => if (l.write t).isSome then some t else lastWrite l t

theorem lastWrite_spec (l : Reuse.Log α) (n : Nat) :
    match lastWrite l n with
    | none => Reuse.before l n = l.initial ∧ ∀ t, t < n → l.write t = none
    | some w => w < n ∧ l.write w = some (Reuse.before l n) ∧
        ∀ t, w < t → t < n → l.write t = none := by
  induction n with
  | zero => exact ⟨rfl,by omega⟩
  | succ n ih =>
    cases atN : l.write n with
    | some v => simp [lastWrite,atN,Reuse.before]; omega
    | none =>
      simp only [lastWrite,atN,Option.isSome_none,Bool.false_eq_true,if_false,
        Reuse.before,Option.getD_none]
      cases prior : lastWrite l n with
      | none =>
        rw [prior] at ih
        exact ⟨ih.1,fun t lt => if eq : t = n then eq ▸ atN else ih.2 t (by omega)⟩
      | some w =>
        rw [prior] at ih
        exact ⟨by omega,ih.2.1,fun t lo hi =>
          if eq : t = n then eq ▸ atN else ih.2.2 t lo (by omega)⟩

/-- The lookup's publication is computed from the key slot, separately for a
    String, a nonzero long, and the flag that represents numeric zero. -/
def publication (tr : Trace) (item : Nat) (q : Key) (read : Nat) :=
  lastWrite (tr.log (keySlot item q)) read

theorem source {tr : Trace} (ok : Consistent tr) {item q t e v}
    (unset : tr.initial (keySlot item q) ≠ expectedValue q)
    (ev : tr.event t = some e) (field : e.loc = keySlot item q)
    (rd : e.access = .read v) (branch : testedValue q v = some true) :
    ∃ w, publication tr item q t = some w ∧ w < t ∧
      (tr.log (keySlot item q)).write w = some (expectedValue q) ∧
      ∀ k, w < k → k < t → (tr.log (keySlot item q)).write k = none := by
  have read := read_value ok ev (v := v) (by simp [rd,Access.old])
  rw [field,(tested_value _ _).mp branch] at read
  have h := lastWrite_spec (tr.log (keySlot item q)) t
  cases found : lastWrite (tr.log (keySlot item q)) t with
  | none =>
    rw [found] at h
    exact (unset (h.1.symm.trans read)).elim
  | some w =>
    rw [found] at h
    exact ⟨w,found,h.1,read ▸ h.2.1,h.2.2⟩

/-- Across any in-place reset on the same cell, either the credit came first
    or its successful revalidation observed a publication after the clear.
    The disjunction is inferred. Neither the source write nor an A/B choice is input. -/
theorem across_reset {x : JMM.Execution} (legal : JMM.Legal x) (item cell call : Nat) (q : Key)
    (enter check add leave clear sample reset : Nat)
    (chronology : enter < check ∧ check < add ∧ add < leave ∧ clear < sample ∧ sample < reset)
    (initKey : x.initial (keySlot item q) ≠ expectedValue q)
    (keyRead : ∃ e v, (JMM.trace x).event check = some e ∧ e.loc = keySlot item q ∧
      e.access = .read v ∧ testedValue q v = some true)
    (clearWrite : ∃ e, (JMM.trace x).event clear = some e ∧ e.loc = keySlot item q ∧
      e.access = .write (clearedKeyValue q))
    (resetStore : ∃ e, (JMM.trace x).event reset = some e ∧ e.loc = .rights cell ∧
      e.pc = 201 ∧ e.access = .write (.word 2))
    (credit : ∃ e w, (JMM.trace x).event add = some e ∧ e.call = call ∧ e.loc = .rights cell ∧
      e.pc = 161 ∧ e.access = .add w 2)
    (pinSample : ∃ e, (JMM.trace x).event sample = some e ∧ e.loc = .pins cell ∧ e.access = .read (.word 0))
    (starts : x.initial (.starts cell) = .word 0) (pins : x.initial (.pins cell) = .word 0)
    (supported : ProbeCalls.Supported x cell) (calls : ∀ t, ProbeCalls.InvocationRules x cell call t)
    (pinned : ProbeCalls.stream x cell enter = .pin call)
    (unpins : ∀ t, ProbeCalls.stream x cell t = .unpin call → t = leave) :
    ∃ w, publication (JMM.trace x) item q check = some w ∧
      ((JMM.trace x).log (keySlot item q)).write w = some (expectedValue q) ∧
      (add < reset ∨ clear < w) ∧
      (∃ v, (JMM.trace x).atTime add (.rights cell) = .word v ∧
        (JMM.trace x).atTime (add+1) (.rights cell) = .word (v+2)) ∧
      (JMM.trace x).atTime (reset+1) (.rights cell) = .word 2 := by
  have ok := JMM.consistent legal
  obtain ⟨rd,v,atRead,rf,rv,matched⟩ := keyRead
  obtain ⟨wr,atClear,wf,wv⟩ := clearWrite
  obtain ⟨w,origin,prior,value,last⟩ := source ok initKey atRead rf rv matched
  obtain ⟨a,old,atAdd,_,al,_,av⟩ := credit
  obtain ⟨r,atReset,rl,_,val⟩ := resetStore
  have effect := add_result ok atAdd av
  rw [al] at effect
  have afterReset := update_same atReset
  rw [rl,val] at afterReset
  refine ⟨w,origin,value,?_,⟨old,effect⟩,by simpa [Access.written] using afterReset⟩
  by_cases before : add < reset
  · exact .inl before
  right
  have blocked : ¬check ≤ clear := by
    intro late
    obtain ⟨ledger,rows⟩ := ProbeCalls.reconstruct legal cell call _ _ _ starts
      (ProbeCalls.records_of_execution cell supported) (fun t => ProbeCalls.discipline_of_invocations (calls t)) pinned unpins
    have nonzero := Budget.protected_sample ledger _ ok cell pins rows (t := sample) (by omega) (by omega)
    obtain ⟨s,atSample,sl,zero⟩ := pinSample
    exact nonzero (sl ▸ read_value ok atSample (v := .word 0) (by simp [zero,Access.old]))
  have written : ((JMM.trace x).log (keySlot item q)).write clear = some (clearedKeyValue q) := by
    simp [Trace.log,atClear,wf,wv,Access.written]
  have diff : clearedKeyValue q ≠ expectedValue q := by
    cases q with
    | text => simp [clearedKeyValue,expectedValue]
    | number n =>
      by_cases z : n = 0
      · simp only [clearedKeyValue,expectedValue,if_pos z]; decide
      · simp only [clearedKeyValue,expectedValue,if_neg z,ne_eq,Value.word.injEq]; exact Ne.symm z
  by_cases eq : w = clear
  · subst w; rw [written] at value; exact (diff (Option.some.inj value)).elim
  by_cases earlier : w < clear
  · have gap := last clear earlier (by omega)
    rw [written] at gap; contradiction
  · omega

#print axioms across_reset

/-- Count actual ready-word stores on a physical cell, starting at construction.
    A keyless shortcut does not write the ready word. -/
def readyStore (tr : Trace) (c t : Nat) : Bool :=
  match tr.event t with
  | some e => e.loc == .rights c && e.pc == 201 && e.access == .write (.word 2)
  | none => false

def generation (tr : Trace) (c : Nat) : Nat → Nat
  | 0 => 0
  | t+1 => generation tr c t + (if readyStore tr c t then 1 else 0)

private theorem same_generation {tr c w t} (earlier : w ≤ t)
    (stable : ∀ r, w ≤ r → r < t → readyStore tr c r = false) :
    generation tr c w = generation tr c t := by
  induction t with
  | zero => have := Nat.eq_zero_of_le_zero earlier; subst w; rfl
  | succ t ih =>
    by_cases eq : w = t+1
    · rw [eq]
    · simp [generation,stable t (by omega) (by omega),
        ih (by omega) (fun r lo hi => stable r lo (by omega))]

/-- Facts at each actual ready-word store. The key has been cleared at the pin
    sample. The client may publish a new key only after handback. -/
structure ResetSample (tr : Trace) (item cell : Nat) (q : Key) (r : Nat) : Prop where
  sample : ∃ s, s < r ∧ tr.atTime s (.pins cell) = .word 0 ∧
    tr.atTime s (keySlot item q) ≠ expectedValue q ∧
    ∀ k, s ≤ k → k ≤ r → (tr.log (keySlot item q)).write k ≠ some (expectedValue q)

/-- Derive the same physical reuse generation for the granting publication and
    the credit across *arbitrarily many* ready-word stores. The caller supplies
    local instructions and publication discipline, never an epoch or a partition. -/
theorem credit_generation {x : JMM.Execution} (legal : JMM.Legal x) (item cell call : Nat) (q : Key)
    (enter check add leave : Nat) (order : enter < check ∧ check < add ∧ add < leave)
    (initial : x.initial (keySlot item q) ≠ expectedValue q)
    (read : ∃ e v, (JMM.trace x).event check = some e ∧ e.loc = keySlot item q ∧
      e.access = .read v ∧ testedValue q v = some true)
    (faa : ∃ e v, (JMM.trace x).event add = some e ∧ e.call = call ∧
      e.pc = 161 ∧ e.loc = .rights cell ∧ e.access = .add v 2)
    (starts : x.initial (.starts cell) = .word 0) (pins : x.initial (.pins cell) = .word 0)
    (supported : ProbeCalls.Supported x cell) (calls : ∀ t, ProbeCalls.InvocationRules x cell call t)
    (pinned : ProbeCalls.stream x cell enter = .pin call)
    (unpins : ∀ t, ProbeCalls.stream x cell t = .unpin call → t = leave)
    (sites : ∀ r, r < add → readyStore (JMM.trace x) cell r → ResetSample (JMM.trace x) item cell q r) :
    ∃ w v, publication (JMM.trace x) item q check = some w ∧
      generation (JMM.trace x) cell w = generation (JMM.trace x) cell add ∧
      (JMM.trace x).atTime add (.rights cell) = .word v ∧
      (JMM.trace x).atTime (add+1) (.rights cell) = .word (v+2) := by
  have ok := JMM.consistent legal
  obtain ⟨rd,val,ev,loc,op,matched⟩ := read
  obtain ⟨w,src,lt,write,last⟩ := source ok initial ev loc op matched
  obtain ⟨a,v,atA,_,_,c,delta⟩ := faa
  have effect := add_result ok atA delta
  rw [c] at effect
  refine ⟨w,v,src,same_generation (by omega) ?_,effect⟩
  intro r lo hi
  cases h : readyStore (JMM.trace x) cell r with
  | false => rfl
  | true =>
    obtain ⟨s,before,empty,idle,quiet⟩ := (sites r hi h).sample
    by_cases late : s ≤ w
    · exact (quiet w late lo write).elim
    by_cases after : check < s
    · obtain ⟨budget,rows⟩ := ProbeCalls.reconstruct legal cell call _ _ _ starts
        (ProbeCalls.records_of_execution cell supported) (fun t => ProbeCalls.discipline_of_invocations (calls t)) pinned unpins
      exact (Budget.protected_sample budget _ ok cell pins rows (by omega) (by omega) empty).elim
    · have base : (JMM.trace x).atTime (w+1) (keySlot item q) = expectedValue q := by
        change (((JMM.trace x).log _).write w).getD _ = _
        rw [write]; rfl
      apply (idle (Reuse.stable _ (fun v => v = expectedValue q) (a := w+1) (b := s)
        (by omega) base ?_)).elim
      intro k val low high present
      rw [last k (by omega) (by omega)] at present
      contradiction

#print axioms credit_generation
end RefTracker.Bridge.KeyOrigin
