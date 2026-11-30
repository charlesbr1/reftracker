import Lifted
import Synchronization

namespace RefTracker.Bridge.Receiver
open Joint

/-- Operand of a rights VarHandle write, from the symbolic JVM operand stack. -/
def target : Term → Option String
  | .node (.atom op) (.node (.atom "RIGHTS") (.node (.atom register) _)) =>
    if op = "faa" ∨ op = "cas" ∨ op = "set" then some register else none
  | _ => none

def capturedPath (p : Path) : Bool :=
  p.contains (1,Term.app "read current:Lreftracker/RefTracker$Cell;" [.atom "this"]) &&
    p.all (fun entry => match target entry.2 with | none => true | some name => name == "@1")

set_option maxRecDepth 16000 in
private theorem inspected : probePaths.all capturedPath ∧ retirePaths.all capturedPath := by decide

/-- Interpret a saved reference using the actual result of the instruction that
    produced it. A switch of the current cell does not re-execute that load. -/
structure Frame (tr : Trace) where
  thread : Nat
  call : Nat
  item : Nat
  cell : Nat
  load : Nat
  saved : String → Option Nat
  result : ∃ e, tr.event load = some e ∧ e.thread = thread ∧ e.call = call ∧
    e.pc = 1 ∧ e.loc = .current item ∧ e.access = .read (.ref (some cell)) ∧ saved "@1" = some cell

theorem captured {x : JMM.Execution} (legal : JMM.Legal x) (f : Frame (JMM.trace x)) :
    (JMM.trace x).atTime f.load (.current f.item) = .ref (some f.cell) := by
  obtain ⟨read,rd,_,_,_,loc,act,_⟩ := f.result
  have seen := read_value (JMM.consistent legal) rd (v:=.ref (some f.cell)) (by simp [act,Access.old])
  exact loc ▸ seen

/-- Generic VarHandle invocation rule: its location uses the reference operand
    on the stack of this invocation. Other fields or time slices are unrestricted. -/
def executes (tr : Trace) (f : Frame tr) (t pc : Nat) (instruction : Term) (e : Event) :=
  ∃ name c, target instruction = some name ∧ f.saved name = some c ∧
    tr.event t = some e ∧ e.thread = f.thread ∧ e.call = f.call ∧ e.pc = pc ∧ e.loc = .rights c

theorem on_saved {tr f t pc op e} (run : executes tr f t pc op e) (dest : target op = some "@1") :
    tr.event t = some e ∧ e.loc = .rights f.cell := by
  obtain ⟨name,c,toName,saved,evt,_,_,_,whereAt⟩ := run
  have eq : name = "@1" := Option.some.inj (toName.symm.trans dest)
  subst name
  obtain ⟨_,_,_,_,_,_,_,snap⟩ := f.result
  have eq := Option.some.inj (saved.symm.trans snap)
  exact ⟨evt,eq ▸ whereAt⟩

/-- Credit, either close CAS, decrement and rearm all target the cell initially
    read by this invocation. Even a successful delayed RMW leaves the counter of
    every distinct successor unchanged, regardless of either counter's value. -/
theorem isolated {x : JMM.Execution} (legal : JMM.Legal x) {p : Path}
    (code : p ∈ probePaths ∨ p ∈ retirePaths) {pc : Nat} {op : Term} (path : (pc,op) ∈ p)
    (f : Frame (JMM.trace x)) {t e} (step : executes (JMM.trace x) f t pc op e) :
    ∃ c, (JMM.trace x).atTime f.load (.current f.item) = .ref (some c) ∧ e.loc = .rights c ∧
      ∀ next, next ≠ c → (JMM.trace x).atTime (t+1) (.rights next) = (JMM.trace x).atTime t (.rights next) := by
  have cert : capturedPath p := code.elim (List.all_eq_true.mp inspected.1 p) (List.all_eq_true.mp inspected.2 p)
  obtain ⟨name,receiver,dest,saved,evt,_,_,_,location⟩ := step
  simp only [capturedPath,Bool.and_eq_true] at cert
  have targets := List.all_eq_true.mp cert.2 (pc,op) path
  simp [dest] at targets
  subst name
  obtain ⟨_,_,_,_,_,_,_,snap⟩ := f.result
  have same : receiver = f.cell := Option.some.inj (saved.symm.trans snap)
  subst receiver
  exact ⟨f.cell,captured legal f,location,fun next distinct => update_other evt (by simp [location,Ne.symm distinct])⟩

#print axioms isolated
end RefTracker.Bridge.Receiver
