import Contracts
import ReturnExecution
import CapturedReceiver

namespace RefTracker.Bridge

/-- PC 54 is the last volatile read on the no-write path. PCs 83 and 123
    are the winning fast and fallback CAS instructions on the captured cell. -/
def decision (p : Path) (pc : Nat) :=
  (pc == 54 && Contracts.shortcut p) || Contracts.site p pc

private def effectAt (pc : Nat) (old : Joint.Value) : Joint.Access :=
  if pc = 54 then .read (.word 0) else .cas old (.word (if pc = 83 then 2 else 0)) (.word 1) true

def outcome (tr : Joint.Trace) (cell pc t : Nat) : Prop :=
  if pc = 54 then tr.atTime t (.pins cell) = .word 0 ∧
    tr.atTime (t+1) (.rights cell) = tr.atTime t (.rights cell)
  else tr.atTime t (.rights cell) = .word (if pc = 83 then 2 else 0) ∧
    tr.atTime (t+1) (.rights cell) = .word 1

/-- Both the heap and the returner's generation are reconstructed. Remaining
    input contracts identify the invocation, its path through other calls and
    the legal ownership commands associated with the observed Java effects. -/
theorem closing_origin {p : Path} (path : p ∈ retirePaths) (won : Contracts.wins p)
    {x : JMM.Execution} (legal : JMM.Legal x) (f : Receiver.Frame (JMM.trace x)) (tick : Nat → Nat)
    (cmd : Nat → ReturnExecution.Cmd)
    (enabled : ∀ pc, decision p pc → ∀ t, t ≤ tick pc → ReturnExecution.enabled (ReturnExecution.state cmd t) (cmd t))
    (captured : cmd f.load = .capture)
    (actual : ∀ pc, decision p pc → cmd (tick pc) = ReturnExecution.decisionCmd pc)
    (interval : ∀ pc, decision p pc → f.load < tick pc ∧
      ∀ n, f.load < n → n < tick pc → ReturnExecution.continuing (cmd n))
    (binding : ∀ pc, decision p pc → ∃ e old,
      (JMM.trace x).event (tick pc) = some e ∧ e.thread = f.thread ∧ e.call = f.call ∧ e.pc = pc ∧
      e.loc = (if pc = 54 then .pins f.cell else .rights f.cell) ∧ e.access = effectAt pc old) :
    (JMM.trace x).atTime f.load (.current f.item) = .ref (some f.cell) ∧
    ∃ pc, (pc = 54 ∨ pc = 83 ∨ pc = 123) ∧
      (ReturnExecution.state cmd f.load).generation = (ReturnExecution.state cmd (tick pc)).generation ∧
      outcome (JMM.trace x) f.cell pc (tick pc) ∧
      (if pc = 54 then (ReturnExecution.state cmd (tick pc+1)).generation =
          (ReturnExecution.state cmd f.load).generation+1 ∧ Retirement.rights (ReturnExecution.state cmd (tick pc+1)) = 1
       else (ReturnExecution.state cmd (tick pc+1)).generation = (ReturnExecution.state cmd f.load).generation ∧
          (ReturnExecution.state cmd (tick pc+1)).closed = true) := by
  refine ⟨Receiver.captured legal f,?_⟩
  have finish (pc) (w : decision p pc) :
      (ReturnExecution.state cmd f.load).generation = (ReturnExecution.state cmd (tick pc)).generation ∧
      outcome (JMM.trace x) f.cell pc (tick pc) := by
    obtain ⟨before,through⟩ := interval pc w
    refine ⟨Retirement.pending_origin (ReturnExecution.pending_from_capture cmd (fun j hj => enabled pc w j (by omega)) captured before through),?_⟩
    obtain ⟨e,old,evt,_,_,_,loc,act⟩ := binding pc w
    by_cases h : pc = 54
    · simp only [effectAt,if_pos h] at act loc
      have seen := Joint.read_value (JMM.consistent legal) evt (v:=.word 0) (by simp [act,Joint.Access.old])
      rw [loc] at seen
      have other := Joint.update_other evt (l:=.rights f.cell) (by simp [loc])
      simpa [outcome,h] using And.intro seen other
    · simp only [effectAt,if_neg h] at act loc
      have res := Joint.cas_result (JMM.consistent legal) evt act
      rw [loc] at res
      simpa [outcome,h] using And.intro (res.1.mp rfl) res.2
  have both (pc) (w : decision p pc) := by
    have f := finish pc w
    have post := ReturnExecution.decision_post cmd (tick pc) pc (enabled pc w _ (Nat.le_refl _)) (actual pc w)
    rw [←f.1] at post
    exact And.intro f.1 (And.intro f.2 post)
  rcases Contracts.winning_site path won with s | w | w
  · exact ⟨54,Or.inl rfl,both 54 (by simp [decision,s])⟩
  · exact ⟨83,Or.inr (Or.inl rfl),both 83 (by simp [decision,w])⟩
  · exact ⟨123,Or.inr (Or.inr rfl),both 123 (by simp [decision,w])⟩

#print axioms closing_origin
end RefTracker.Bridge
