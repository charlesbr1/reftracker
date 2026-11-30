import OutstandingCAS
import RevivalPin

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
end RefTracker.Bridge.FallbackFrames
