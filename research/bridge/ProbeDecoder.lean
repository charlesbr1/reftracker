import ProbeExecution
import LiveThreads

namespace RefTracker.Bridge.ProbeCalls
open Joint

/-- Include a check only if its acquisition actually issues a ticket somewhere
    in this prefix. A call interrupted before the FAA consumes no lifetime slot. -/
private def issuer (x : JMM.Execution) (cell id : Nat) : Option Nat :=
  (List.range x.count).findSome? fun j => match x.action j with
    | some ⟨thread,call,_,.starts c,.add _ d⟩ =>
      if c = cell ∧ id = call ∧ d = 1 then some thread else none
    | _ => none

private def issues (x : JMM.Execution) (cell id : Nat) := (issuer x cell id).isSome

/-- Decode writes on one physical cell. An unsupported write fails the decoder.
    A helper carries the identity of the enclosing checked acquisition. -/
def decode (cell : Nat) (usesTicket : Nat → Bool) : Option Event → Option Action
  | some ⟨_,id,_,.starts c,op⟩ => if c ≠ cell then some .skip else match op with
    | .read (.word w) => some (if Budget.valid w ∧ usesTicket id then .check id else .skip)
    | .add _ d => if d = 1 then some (.issue id) else none
    | _ => none
  | some ⟨_,id,_,.pins c,op⟩ => if c ≠ cell then some .skip else match op with
    | .add _ d => if d = 1 then some (.pin id) else if d = -1 then some (.unpin id) else none
    | .bitOr _ m => if m = PhysicalPins.mask then some .seal else none
    | .read _ => some .skip
    | _ => none
  | _ => some .skip

private theorem found {tr t e id l op} (atE : tr.event t = some e)
    (i : e.call = id) (loc : e.loc = l) (act : e.access = op) : EventAt tr t id l op :=
  ⟨e,atE,i,loc,act⟩

private theorem no_write {tr : Trace} {t e} (atE : tr.event t = some e)
    (unchanged : e.access.written = none) (c) : quiet tr c t := by
  simp [quiet,Trace.log,atE,unchanged]

private theorem elsewhere {tr : Trace} {t e} (atE : tr.event t = some e) (c)
    (np : e.loc ≠ .pins c) (ns : e.loc ≠ .starts c) : quiet tr c t := by
  simp [quiet,Trace.log,atE,np,ns]

set_option maxHeartbeats 1200000 in
private theorem decoded {tr : Trace} (c t) (ticket : Nat → Bool) {a}
    (got : decode c ticket (tr.event t) = some a) : Recorded tr c t a := by
  cases ev : tr.event t with
  | none => simp [ev,decode] at got; subst a; simp [Recorded,quiet,Trace.log,ev]
  | some e =>
    obtain ⟨thread,id,pc,loc,op⟩ := e
    rw [ev] at got
    cases loc <;> try (simp [decode] at got; subst a; exact elsewhere ev _ (by decide) (by decide))
    all_goals rename_i cell
    all_goals by_cases eq : cell = c
    all_goals try (simp [decode,eq] at got; subst a; exact elsewhere ev _ (by simp [eq]) (by simp [eq]))
    all_goals subst cell; cases op <;> simp only [decode,ne_eq,not_true_eq_false,if_false] at got
    all_goals try (rename_i v; cases v <;> simp only at got)
    all_goals repeat' split at got
    all_goals simp only [Option.some.injEq] at got
    all_goals try contradiction
    all_goals subst a
    all_goals simp only [Recorded]
    all_goals first
      | exact no_write ev (by rfl) _
      | (rename_i w d h; subst d; exact ⟨w,found ev rfl rfl rfl⟩)
      | (rename_i w d _ h; subst d; exact ⟨w,found ev rfl rfl rfl⟩)
      | (rename_i w m h; subst m; exact ⟨id,w,found ev rfl rfl rfl⟩)
      | (rename_i w h; exact ⟨w,h.1,found ev rfl rfl rfl⟩)

noncomputable def stream (x : JMM.Execution) (c t : Nat) : Action :=
  (decode c (issues x c) ((JMM.trace x).event t)).getD .skip

/-- Events and their per-cell classification come from the same execution. A
    caller supplies the allowed effect vocabulary, never a second event stream. -/
theorem records_of_execution {x : JMM.Execution} (c : Nat)
    (supported : ∀ t, (decode c (issues x c) ((JMM.trace x).event t)).isSome) :
    ∀ t, Recorded (JMM.trace x) c t (stream x c t) := by
  intro t
  have ok := supported t
  unfold stream
  cases h : decode c (issues x c) ((JMM.trace x).event t) with
  | none => simp [h] at ok
  | some a => exact decoded c t _ h

/-- The allowed operations are tested directly on the physical trace. -/
def Supported (x : JMM.Execution) (c : Nat) := ∀ t, (decode c (issues x c) ((JMM.trace x).event t)).isSome

/-- The threads that can still issue are simultaneously alive. Their positive
    JDK thread ids are distinct. Stranded pins never enter this population. -/
def InvocationRules (x : JMM.Execution) (c mine t : Nat) : Prop :=
  let b := book mine (stream x c) t
  match stream x c t with
  | .check id => LiveThreads.Valid Budget.threads
      ((id :: b.checked).map (fun call => (issuer x c call).getD 0))
  | a => localStep mine b a

theorem discipline_of_invocations {x c mine t} (h : InvocationRules x c mine t) :
    Discipline mine (book mine (stream x c) t) (stream x c t) := by
  unfold InvocationRules at h
  cases a : stream x c t <;> simp only [a,Discipline] at h ⊢ <;> try exact h
  simpa using LiveThreads.cardinality h

end RefTracker.Bridge.ProbeCalls
