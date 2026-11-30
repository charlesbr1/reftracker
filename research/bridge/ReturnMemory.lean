import CallbackPrefix
import Synchronization

namespace RefTracker.Bridge.ReturnMemory
open CheckoutRights Joint

/-- The observation is an instruction on this physical counter at this tick.
    The CAS success bit is the one returned by VarHandle. -/
private def instruction (tr : Trace) (cell t pc : Nat) (call : Option Nat) (act : Access) :=
  ∃ e, tr.event t = some e ∧ e.loc = .rights cell ∧ e.pc = pc ∧
    (∀ id, call = some id → e.call = id) ∧ e.access = act

def observed (tr : Trace) (cell t : Nat) (r : Row) : Prop :=
  let w := BitVec.ofNat 64 r.before
  r.before < modulus ∧ match r.op with
  | .skip | .handoff _ _ => tr.atTime t (.rights cell) = .word w ∧ (tr.log (.rights cell)).write t = none
  | .rearm => tr.atTime t (.rights cell) = .word w ∧ instruction tr cell t 201 none (.write (.word 2))
  | .retain _ k => instruction tr cell t 53 none (.add w (BitVec.ofNat 64 (2*k)))
  | .probe _ => instruction tr cell t 161 none (.add w 2)
  | .subtract _ id => instruction tr cell t 103 (some id) (.add w (-2))
  | .shortcut _ id => instruction tr cell t 6 (some id) (.read (.word w))
  | .fast _ id seen => seen < modulus ∧ ∃ won, instruction tr cell t 83 (some id)
      (.cas (.word w) (.word (BitVec.ofNat 64 seen))
        (.word (if seen = 2 then 1 else BitVec.ofNat 64 seen - 2)) won)
  | .zeroCAS id => ∃ won, instruction tr cell t 123 (some id) (.cas (.word w) (.word 0) (.word 1) won)

private theorem observation {tr c t pc id act} (legal : Consistent tr)
    (ev : instruction tr c t pc id act) {v} (reads : act.old = some v) :
    tr.atTime t (.rights c) = v ∧
    tr.atTime (t+1) (.rights c) = act.written.getD v := by
  obtain ⟨e,atE,loc,_,_,op⟩ := ev
  have before := read_value legal atE (v:=v) (op.symm ▸ reads)
  exact ⟨loc ▸ before,loc ▸ (by rw [update_same atE,before,op])⟩

private theorem unsigned_eq {a b : Nat} (ha : a < modulus) (hb : b < modulus) :
    BitVec.ofNat 64 a = BitVec.ofNat 64 b ↔ a = b := by
  constructor
  · intro e
    have h := congrArg BitVec.toNat e
    simpa [BitVec.toNat_ofNat,Nat.mod_eq_of_lt ha,Nat.mod_eq_of_lt hb] using h
  · intro e; rw [e]

private theorem cas_bit {tr c t pc id old exp new won} (ok : Consistent tr)
    (ev : instruction tr c t pc id (.cas old exp new won)) : won = true ↔ old = exp := by
  obtain ⟨e,atE,_,_,_,op⟩ := ev
  exact ok.strongCAS t e old exp new won atE op

private theorem add_word (w k : Nat) :
    BitVec.ofNat 64 w + BitVec.ofNat 64 k = BitVec.ofNat 64 ((w+k)%modulus) := by
  apply BitVec.eq_of_toNat_eq
  simp only [BitVec.toNat_add,BitVec.toNat_ofNat,modulus,Nat.mod_mod]
  exact (Nat.add_mod _ _ _).symm

private theorem sub_word (w : Nat) (bound : w < modulus) :
    BitVec.ofNat 64 w - 2 = BitVec.ofNat 64 ((w + modulus - 2) % modulus) := by
  apply BitVec.eq_of_toNat_eq
  simp only [BitVec.toNat_sub,BitVec.toNat_ofNat,modulus,Nat.mod_mod,Nat.mod_eq_of_lt bound]
  rfl

private theorem row_effect {tr c t r} (ok : Consistent tr) (row : observed tr c t r) :
    tr.atTime t (.rights c) = .word (BitVec.ofNat 64 r.before) ∧
    tr.atTime (t+1) (.rights c) = .word (BitVec.ofNat 64 (wordAfter r.before r.op)) := by
  obtain ⟨a,w⟩ := r
  obtain ⟨bound,ev⟩ := row
  cases a with
  | skip | handoff =>
    obtain ⟨before,unchanged⟩ := ev
    refine ⟨before,?_⟩
    change (((tr.log (.rights c)).write t).getD _) = _
    rw [unchanged]; exact before
  | rearm =>
    obtain ⟨before,e,atE,loc,_,_,op⟩ := ev
    exact ⟨before,loc ▸ (by rw [update_same atE,op]; rfl)⟩
  | retain holder k =>
    obtain ⟨before,after⟩ := observation ok ev (v:=.word _) rfl
    exact ⟨before,after.trans (congrArg Value.word (add_word w (2*k)))⟩
  | probe holder =>
    obtain ⟨before,after⟩ := observation ok ev (v:=.word _) rfl
    exact ⟨before,after.trans (congrArg Value.word (add_word w 2))⟩
  | subtract holder call =>
    obtain ⟨before,after⟩ := observation ok ev (v:=.word _) rfl
    exact ⟨before,after.trans (congrArg Value.word (sub_word w bound))⟩
  | shortcut holder call => exact observation ok ev (v:=.word _) rfl
  | fast holder call seen =>
    obtain ⟨bounded,won,op⟩ := ev
    obtain ⟨before,after⟩ := observation ok op (v:=.word _) rfl
    have bit := cas_bit ok op
    simp only [Value.word.injEq,unsigned_eq bound bounded] at bit
    refine ⟨before,?_⟩
    by_cases hit : w = seen
    · subst seen
      have yes := bit.mpr rfl
      by_cases last : w = 2
      · simpa [wordAfter,Access.written,yes,last] using after
      · simp only [Access.written,yes,if_true,if_neg last,Option.getD] at after
        change _ = .word (BitVec.ofNat 64 (wordAfter w (.fast holder call w)))
        rw [after]; exact congrArg Value.word (by simpa [wordAfter,last] using sub_word w bound)
    · have no : won = false := by cases won <;> simp_all
      simpa [wordAfter,Access.written,no,hit] using after
  | zeroCAS call =>
    obtain ⟨won,op⟩ := ev
    obtain ⟨before,after⟩ := observation ok op (v:=.word _) rfl
    have bit := cas_bit ok op
    change won = true ↔ Value.word (BitVec.ofNat 64 w) = Value.word (BitVec.ofNat 64 0) at bit
    simp only [Value.word.injEq,unsigned_eq bound (by decide : 0 < modulus)] at bit
    refine ⟨before,?_⟩
    by_cases zero : w = 0
    · simpa [wordAfter,Access.written,bit.mpr zero,zero] using after
    · have no : won = false := by cases won <;> simp_all
      simpa [wordAfter,Access.written,no,zero] using after

/-- Walk the actual synchronization order. Handoffs in client code may share a
    boundary without adding a JVM synchronization action. Unrelated instructions
    may be skipped only if they leave this physical counter unchanged. -/
inductive Recorded (tr : Trace) (cell : Nat) : Nat → List Row → Prop
  | done (t) : Recorded tr cell t []
  | tick {t r rs} (atPC : observed tr cell t r) (rest : Recorded tr cell (t+1) rs) :
      Recorded tr cell t (r::rs)
  | handoff {t w a d rs} (bounded : w < modulus) (same : tr.atTime t (.rights cell) = .word (BitVec.ofNat 64 w))
      (rest : Recorded tr cell t rs) : Recorded tr cell t (⟨.handoff a d,w⟩::rs)
  | unrelated {t rs} (unchanged : (tr.log (.rights cell)).write t = none)
      (rest : Recorded tr cell (t+1) rs) : Recorded tr cell t rs

def finalBook (b : Book) : List Row → Book
  | [] => b
  | r::rs => finalBook (advance r.before b r.op) rs

private theorem next_fits (w) (a : Op) (bw : w < modulus) : wordAfter w a < modulus := by
  have reduced (n : Nat) := Nat.mod_lt n (show 0 < modulus by decide)
  cases a with
  | rearm => exact (by decide : 2 < modulus)
  | skip | handoff | shortcut => exact bw
  | subtract | retain | probe => exact reduced _
  | fast _ _ seen =>
    by_cases eq : w = seen
    · have hit : ¬ w ≠ seen := fun h => h eq
      by_cases last : seen = 2
      · simpa only [wordAfter,if_neg hit,if_pos last] using (show 1 < modulus by decide)
      · simpa only [wordAfter,if_neg hit,if_neg last] using reduced (w+modulus-2)
    · simpa only [wordAfter,if_pos eq] using bw
  | zeroCAS =>
    by_cases eq : w = 0
    · simpa only [wordAfter,if_pos eq] using (show 1 < modulus by decide)
    · simpa only [wordAfter,if_neg eq] using bw

private theorem construct {x : JMM.Execution} (legal : JMM.Legal x) (k cell : _) (rs : List Row)
    (t : Nat) (b : Book) (w : Nat) (fits : w < modulus)
    (first : (JMM.trace x).atTime t (.rights cell) = .word (BitVec.ofNat 64 w))
    (record : Recorded (JMM.trace x) cell t rs) (client : PendingReturns.LegalRows k b rs) :
    ∃ final, Run k b w rs (finalBook b rs) final := by
  induction record generalizing b w with
  | done => exact ⟨_,.done _ _⟩
  | tick row _ ih =>
    obtain ⟨allowed,remaining⟩ := client
    obtain ⟨before,after⟩ := row_effect (JMM.consistent legal) row
    have same := (unsigned_eq fits row.1).mp (Value.word.inj (first.symm.trans before))
    subst w
    obtain ⟨final,run⟩ := ih _ _ (next_fits _ _ row.1) after remaining
    exact ⟨final,.step allowed run⟩
  | handoff bounded same _ ih =>
    have eq := (unsigned_eq fits bounded).mp (Value.word.inj (first.symm.trans same))
    subst w
    obtain ⟨final,run⟩ := ih _ _ bounded same client.2
    exact ⟨final,.step client.1 run⟩
  | unrelated unchanged _ ih =>
    apply ih _ _ fits _ client
    change (((JMM.trace x).log (.rights cell)).write _).getD _ = _
    rw [unchanged]; exact first

/-- For normally accounted, completed return invocations, exactly one callback
    instruction iff the checkout is drained. No prior ownership state, elected
    last return, enabled retirement commands or callback count is supplied. -/
theorem callbacks {x : JMM.Execution} (legal : JMM.Legal x) (k : Bool) (cell t root : Nat)
    (rs : List Row) (n : Nat) (initialWord : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (record : Recorded (JMM.trace x) cell t rs) (client : PendingReturns.Client k (initial root) rs)
    (calls : JavaReturns.Calls rs n) :
    n ≤ 1 ∧ (n = 1 ↔ (finalBook (initial root) rs).owners = []) := by
  obtain ⟨_,run⟩ := construct legal k cell rs t _ 2 (by decide) initialWord record (PendingReturns.actual_fallbacks (PendingReturns.complete_pieces calls) client)
  exact JavaReturns.last_return run calls

/-- At every observed prefix, an attempted callback implies a drained ledger.
    Other return invocations and the winner may still be suspended. -/
theorem prefix_callbacks {x : JMM.Execution} (legal : JMM.Legal x) (k : Bool) (cell t root : Nat)
    (es : List CallbackPrefix.Event) (initialWord : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (record : Recorded (JMM.trace x) cell t (CallbackPrefix.physical es))
    (client : PendingReturns.Client k (initial root) (CallbackPrefix.physical es))
    (calls : CallbackPrefix.Running es) :
    CallbackPrefix.count es ≤ 1 ∧ (0 < CallbackPrefix.count es →
      (finalBook (initial root) (CallbackPrefix.physical es)).owners = []) := by
  have permitted := PendingReturns.actual_fallbacks (CallbackPrefix.pieces calls) client
  obtain ⟨_,run⟩ := construct legal k cell _ t _ 2 (by decide) initialWord record permitted
  obtain ⟨good,tally,_⟩ := balances run (start _ _)
  have bound := CallbackPrefix.no_extra_callbacks calls
  unfold CallbackPrefix.weight at bound
  change (finalBook (initial root) (CallbackPrefix.physical es)).winners.length = 0 + _ at tally
  rw [Nat.zero_add] at tally
  cases good with
  | live z _ _ _ => rw [z] at tally; simp at tally; exact ⟨by omega,by omega⟩
  | retired once empty _ => exact ⟨by omega,fun _ => empty⟩

#print axioms prefix_callbacks
#print axioms callbacks
end RefTracker.Bridge.ReturnMemory
