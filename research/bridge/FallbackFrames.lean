import OutstandingCAS
import RevivalPin
import ReadyOrigin

namespace RefTracker.Bridge.FallbackFrames
open Joint OutstandingCAS

private def cas := Term.app "cas" [.atom "RIGHTS",.atom "@1",.atom "0",.atom "1"]
private def sub := Term.app "faa" [.atom "RIGHTS",.atom "@1",.atom "-2"]
private def equalTwo := Term.app "ifne no" [.app "lcmp" [.atom "@103",.atom "2"]]

set_option maxRecDepth 16000 in
private theorem sites : retirePaths.all (fun p => !p.contains (123,cas) ||
    (p.contains (103,sub) && p.contains (114,equalTwo))) := by decide

/-- Per-frame JVM observations. A single activation of this acyclic method
    executes each PC at most once. No field identifies the checkout. -/
structure Visit (x : JMM.Execution) (cell id t : Nat) where
  frame : Sites x
  call : frame.call = id
  receiver : frame.cell = cell
  path : Path
  member : path ∈ retirePaths
  atCAS : path.contains (123,cas)
  tick : frame.tick 123 = t
  order : x.program (frame.index 103) (frame.index 123)
  old : Word
  operand : path.contains (114,equalTwo) → old = 2
  faa : path.contains (103,sub) → ∃ e, Receiver.executes (JMM.trace x) frame.toFrame
    (frame.tick 103) 103 sub e ∧ e.access = .add old (-2)
  once : ∀ k, attempt (JMM.trace x) cell k = some id → k = frame.tick 123

theorem paired {x : JMM.Execution} (legal : JMM.Legal x) {c id t} (v : Visit x c id t) :
    Pending (JMM.trace x) c id t := by
  have scan := List.all_eq_true.mp sites v.path v.member
  simp only [v.atCAS,Bool.not_true,Bool.false_or,Bool.and_eq_true] at scan
  obtain ⟨e,op,delta⟩ := v.faa scan.1
  obtain ⟨atE,loc⟩ := Receiver.on_saved op (by rfl)
  obtain ⟨_,_,_,_,_,_,call,pc,_⟩ := op
  rw [v.receiver] at loc
  have step : debit (JMM.trace x) c (v.frame.tick 103) = some id := by
    simp [debit,atE,loc,pc,delta,v.operand scan.2,call,v.call]
  have earlier := (JMM.rank_order legal (v.frame.fits 103) (v.frame.fits 123)).mpr
    (legal.programOrder _ _ (v.frame.fits 103) (v.frame.fits 123) v.order)
  change v.frame.tick 103 < v.frame.tick 123 at earlier
  rw [v.tick] at earlier
  exact ⟨_,earlier,step,fun k _ lt h => (Nat.ne_of_lt lt) ((v.once k h).trans v.tick)⟩

/-- At an empty pin sample with a nonzero counter, no earlier call can still
    owe a zero CAS if every non-CAS exit from zero before that sample was a
    normally marked lookup. Uses the entire physical cell history, allowing
    any number of in-place reuses, without a preassigned per-checkout ledger. -/
theorem no_pending_at_sample {x : JMM.Execution} (legal : JMM.Legal x) (c t : Nat)
    (frames : ∀ k id, attempt (JMM.trace x) c k = some id → Nonempty (Visit x c id k))
    (zero : (JMM.trace x).atTime t (.pins c) = .word 0)
    (nonzero : (JMM.trace x).atTime t (.rights c) ≠ .word 0)
    (tickets : x.initial (.starts c) = .word 0) (pins : x.initial (.pins c) = .word 0)
    (supported : ProbeCalls.Supported x c)
    (origins : ∀ k, k < t → ZeroExit (JMM.trace x) c k → ∃ p : RevivalPin.Normal x c,
      p.site.tick 161 = k ∧ ∀ s, ProbeCalls.InvocationRules x c p.site.call s) :
    ∀ id, ¬Pending (JMM.trace x) c id t := by
  intro id debt
  obtain ⟨k,before,exit⟩ := crossing_witness legal c
    (fun k id a => (frames k id a).elim (paired legal)) debt nonzero
  obtain ⟨p,atK,rules⟩ := origins k before exit
  exact RevivalPin.no_empty_sample_after_revival legal c t p tickets pins supported rules (atK ▸ before) zero

#print axioms no_pending_at_sample

def ownedOp : CheckoutRights.Op → Bool
  | .retain .. | .subtract .. | .fast .. => true
  | _ => false

private theorem nonzero_of_closed {tr c t} (closed : ReadyOrigin.Closed tr c t) :
    tr.atTime t (.rights c) ≠ .word 0 := by
  obtain ⟨w,word,odd⟩ := closed
  intro zero
  rw [zero] at word; cases word; contradiction

def Revival (tr : Trace) (cell t : Nat) : Prop := ∃ e, tr.event t = some e ∧
  e.loc = .rights cell ∧ e.pc = 161 ∧ e.access = .add 0 2

/-- Classify a physical transition out of zero. Ownership is used only for
    instructions that require a live right. A ready store sees an odd word. -/
private theorem revival_of_exit {tr c t} (ok : Consistent tr) (phys : CounterDecoder.Tick tr c t)
    (owns : ∀ r, ReturnMemory.observed tr c t r → ownedOp r.op → r.before ≠ 0)
    (stored : ∀ id, ReadyOrigin.readyAt tr c t = some id → ReadyOrigin.Closed tr c t)
    (exit : ZeroExit tr c t) : Revival tr c t := by
  obtain ⟨zero,next,notCAS⟩ := exit
  cases phys with
  | quiet gap =>
    apply (next ?_).elim
    change ((tr.log (.rights c)).write t).getD _ = _
    rw [gap]; exact zero
  | instruction r step =>
    have ⟨word,after⟩ := ReturnMemory.row_effect ok step
    have val := congrArg BitVec.toNat (Value.word.inj (word.symm.trans zero))
    have bound := step.1
    rw [BitVec.toNat_ofNat,Nat.mod_eq_of_lt bound] at val
    obtain ⟨op,w⟩ := r
    change w = 0 at val
    subst w
    cases op with
    | retain | subtract | fast => exact (owns _ step rfl rfl).elim
    | skip | handoff | shortcut => exact (next after).elim
    | probe =>
      obtain ⟨_,e,ev,loc,pc,_,a⟩ := step
      exact ⟨e,ev,loc,pc,a⟩
    | rearm =>
      obtain ⟨_,_,e,ev,loc,pc,_,a⟩ := step
      exact (nonzero_of_closed (stored e.call (by simp [ReadyOrigin.readyAt,ev,loc,pc,a])) zero).elim
    | zeroCAS call =>
      obtain ⟨_,b,e,ev,loc,pc,_,a⟩ := step
      simp [attempt,ev,loc,pc,a,guard] at notCAS

/-- Intersect the actual retirement frame, physical word parity and probe
    history. A loan id, a nonzero word at the sample and a partition into
    checkouts are all derived or unnecessary here. -/
theorem no_pending_at_rearm_sample {x : JMM.Execution} (legal : JMM.Legal x) (c : Nat)
    (physical : ∀ t, Nonempty (CounterDecoder.Tick (JMM.trace x) c t))
    (frames : ∀ k id, attempt (JMM.trace x) c k = some id → Nonempty (Visit x c id k))
    (stores : ∀ k id, ReadyOrigin.readyAt (JMM.trace x) c k = some id → Nonempty (ReadyOrigin.Frame x c id k))
    {id reset} (f : ReadyOrigin.Frame x c id reset)
    (zero : (JMM.trace x).atTime (f.site.tick 166) (.pins c) = .word 0)
    (tickets : x.initial (.starts c) = .word 0) (pins : x.initial (.pins c) = .word 0)
    (supported : ProbeCalls.Supported x c)
    (owns : ∀ t r, ReturnMemory.observed (JMM.trace x) c t r → ownedOp r.op → r.before ≠ 0)
    (probes : ∀ k, k < f.site.tick 166 → Revival (JMM.trace x) c k → ∃ p : RevivalPin.Normal x c,
      p.site.tick 161 = k ∧ ∀ s, ProbeCalls.InvocationRules x c p.site.call s) :
    ∀ actor, ¬Pending (JMM.trace x) c actor (f.site.tick 166) := by
  have pairedStore t i (h : ReadyOrigin.readyAt (JMM.trace x) c t = some i) :=
    (stores t i h).elim fun v => (ReadyOrigin.owed_at_sample legal v).2
  have ended := ReadyOrigin.sample_closed legal c physical stores f
  apply no_pending_at_sample legal c _ frames zero (nonzero_of_closed ended) tickets pins supported
  intro k lt crossing
  exact probes k lt ((physical k).elim fun step =>
    revival_of_exit (JMM.consistent legal) step (owns k)
      (fun _ h => (ReadyOrigin.ready_origin legal c physical pairedStore h).1) crossing)

#print axioms no_pending_at_rearm_sample
end RefTracker.Bridge.FallbackFrames
