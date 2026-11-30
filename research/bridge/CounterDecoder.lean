import ReturnProjection
import Progress

namespace RefTracker.Bridge.CounterDecoder
open Joint CheckoutRights

private def args (s : String) (xs : List String) := Term.app s (xs.map Term.atom)

/-- Inventory all writes, including attempts that fail and the initializer of a
    fresh cell. A new rights-handle operation requires a corresponding decoder. -/
private def counterSite (method : String) (pc : Nat) (op : Term) : Bool :=
  match op with
  | .node (.atom _) (.node (.atom "RIGHTS") _) =>
    if method == "retainMany" then
      pc == 53 && op == .app "faa" [.atom "RIGHTS",.atom "@21",.app "lmul" [.atom "2",args "i2l" ["additional"]]]
    else if method == "acquire" then pc == 161 && op == args "faa" ["RIGHTS","@1","2"]
    else method == "retire" &&
      ((pc == 83 && (op == args "cas" ["RIGHTS","@1","@6","1"] ||
        op == .app "cas" [.atom "RIGHTS",.atom "@1",.atom "@6",args "lsub" ["@6","2"]])) ||
       (pc == 103 && op == args "faa" ["RIGHTS","@1","-2"]) ||
       (pc == 123 && op == args "cas" ["RIGHTS","@1","0","1"]) ||
       (pc == 201 && op == args "set" ["RIGHTS","@1","2"]))
  | .node (.atom name) _ =>
    !(name.startsWith "write " && name.endsWith "rights:J") ||
      (method == "init Cell" && pc == 8 && op == args "write rights:J" ["this","2"])
  | _ => true

set_option maxRecDepth 16000 in
theorem compiled_sites : Progress.audited.all (fun name => (Progress.library name).elim false
    (fun m => m.paths.all (fun path => path.all (fun site => counterSite name site.1 site.2)))) := by decide

/-- Dynamic holder labels and the outcome of the keyless shortcut come from
    the bound Java frames. Word values and CAS operands come from the heap. -/
structure Frames where
  owner : Nat → Nat
  shortcut : Nat → Bool

inductive Tick (tr : Trace) (cell t : Nat) where
  | quiet (unchanged : (tr.log (.rights cell)).write t = none)
  | instruction (r : Row) (site : ReturnMemory.observed tr cell t r)

private theorem bounded (w : Word) : w.toNat < modulus := w.isLt

private theorem elsewhere {tr : Trace} {c t e} (atE : tr.event t = some e)
    (loc : e.loc ≠ .rights c) : (tr.log (.rights c)).write t = none := by
  simp [Trace.log,atE,loc]

private theorem readOnly {tr : Trace} {c t e} (atE : tr.event t = some e)
    {v} (op : e.access = .read v) : (tr.log (.rights c)).write t = none := by
  simp [Trace.log,atE,op,Access.written]

/-- Decode one synchronization tick for this cell. A failed CAS still records
    the return attempt. An unknown counter write makes decoding fail. -/
def tick (tr : Trace) (frame : Frames) (c t : Nat) : Option (Tick tr c t) :=
  match ev : tr.event t with
  | none => some (.quiet (by simp [Trace.log,ev]))
  | some e =>
    if loc : e.loc = .rights c then
      match op : e.access with
      | .read (.word w) =>
        if pc : e.pc = 6 ∧ frame.shortcut e.call then
          some (.instruction ⟨.shortcut (frame.owner e.call) e.call,w.toNat⟩ (by
            refine ⟨bounded w,e,ev,loc,pc.1,?_,?_⟩
            · intro id h; exact Option.some.inj h
            · simpa using op))
        else some (.quiet (readOnly ev op))
      | .add w d =>
        if pc : e.pc = 103 ∧ d = -2 then
          some (.instruction ⟨.subtract (frame.owner e.call) e.call,w.toNat⟩ (by
            refine ⟨bounded w,e,ev,loc,pc.1,?_,?_⟩
            · intro id h; exact Option.some.inj h
            · simpa [pc.2] using op))
        else if pc : e.pc = 161 ∧ d = 2 then
          some (.instruction ⟨.probe (frame.owner e.call),w.toNat⟩ (by
            refine ⟨bounded w,e,ev,loc,pc.1,by simp,?_⟩
            simpa [pc.2] using op))
        else if pc : e.pc = 53 ∧ 0 < d.toNat / 2 ∧ d.toNat / 2 < 2^31 ∧
            d = BitVec.ofNat 64 (2*(d.toNat/2)) then
          some (.instruction ⟨.retain (frame.owner e.call) (d.toNat/2),w.toNat⟩ (by
            refine ⟨bounded w,e,ev,loc,pc.1,by simp,?_⟩
            simpa only [BitVec.ofNat_toNat] using op.trans (congrArg (Access.add w) pc.2.2.2)))
        else none
      | .cas (.word w) (.word expected) (.word next) won =>
        if pc : e.pc = 83 ∧ next = (if expected.toNat = 2 then 1 else expected-2) then
          some (.instruction ⟨.fast (frame.owner e.call) e.call expected.toNat,w.toNat⟩ (by
            refine ⟨bounded w,bounded expected,won,e,ev,loc,pc.1,?_,?_⟩
            · intro id h; exact Option.some.inj h
            · simpa [pc.2] using op))
        else if pc : e.pc = 123 ∧ expected = 0 ∧ next = 1 then
          some (.instruction ⟨.zeroCAS e.call,w.toNat⟩ (by
            refine ⟨bounded w,won,e,ev,loc,pc.1,?_,?_⟩
            · intro id h; exact Option.some.inj h
            · simpa [pc.2.1,pc.2.2] using op))
        else none
      | .write (.word value) =>
        if pc : e.pc = 201 ∧ value = 2 then
          match old : tr.atTime t (.rights c) with
          | .word w => some (.instruction ⟨.rearm,w.toNat⟩ (by
              exact ⟨bounded w,by simpa using old,e,ev,loc,pc.1,by simp,by simpa [pc.2] using op⟩))
          | _ => none
        else none
      | _ => none
    else some (.quiet (elsewhere ev loc))

/-- Each tick consumes one physical action. Client handoffs and the parent's
    callback instruction are inserted at their observed boundaries. -/
inductive Boundary where
  | sync | handoff (src dst : Nat) | dispatch (call : Nat)

private def ticks : List Boundary → Nat
  | [] => 0 | .sync :: xs => 1 + ticks xs | _ :: xs => ticks xs

abbrev Result (tr : Trace) (c t : Nat) :=
  { log : List CallbackPrefix.Event // ReturnMemory.Recorded tr c t (CallbackPrefix.physical log) }

/-- A successful decode carries its physical replay. No caller supplies a list
    of counter rows, their old values or a witness for skipped writes. -/
def decode (tr : Trace) (frame : Frames) (c t : Nat) : List Boundary → Option (Result tr c t)
  | [] => some ⟨[],.done t⟩
  | .sync :: xs => do
    let step ← tick tr frame c t
    let tail ← decode tr frame c (t+1) xs
    match step with
    | .quiet unchanged => return ⟨tail.val,.unrelated unchanged tail.property⟩
    | .instruction r effect => return ⟨.instruction r :: tail.val,.tick effect tail.property⟩
  | .handoff src dst :: xs => do
    match old : tr.atTime t (.rights c) with
    | .word w =>
      let tail ← decode tr frame c t xs
      return ⟨.instruction ⟨.handoff src dst,w.toNat⟩ :: tail.val,
        .handoff (bounded w) (by simpa using old) tail.property⟩
    | _ => none
  | .dispatch id :: xs => do
    let tail ← decode tr frame c t xs
    return ⟨.callback id :: tail.val,tail.property⟩

/-- The interval may end at any tick of the finite Java synchronization prefix. -/
noncomputable def project (x : JMM.Execution) (frames : Frames) (cell t : Nat) (input : List Boundary) :=
  if t + ticks input ≤ x.count then (decode (JMM.trace x) frames cell t input).map Subtype.val else none

private theorem replay {x frames cell t input log} (accepted : project x frames cell t input = some log) :
    ReturnMemory.Recorded (JMM.trace x) cell t (CallbackPrefix.physical log) := by
  unfold project at accepted
  split at accepted
  · cases result : decode (JMM.trace x) frames cell t input with
    | none => simp [result] at accepted
    | some out => simp [result] at accepted; exact accepted ▸ out.property
  · contradiction

theorem callbacks {x : JMM.Execution} (legal : JMM.Legal x) (keyed : Bool) (cell t root : Nat)
    (frames : Frames) (input : List Boundary) (log : List CallbackPrefix.Event)
    (accepted : project x frames cell t input = some log)
    (start : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (client : PendingReturns.Client keyed (initial root) (CallbackPrefix.physical log))
    (calls : Nat → Option ReturnProjection.Descriptor) (checked : ReturnProjection.check false calls log) :
    CallbackPrefix.count log ≤ 1 ∧ (0 < CallbackPrefix.count log →
      (ReturnMemory.finalBook (initial root) (CallbackPrefix.physical log)).owners = []) :=
  ReturnProjection.callbacks legal keyed cell t root log start (replay accepted) client (ReturnProjection.checked checked)

theorem completed {x : JMM.Execution} (legal : JMM.Legal x) (keyed : Bool) (cell t root : Nat)
    (frames : Frames) (input : List Boundary) (log : List CallbackPrefix.Event)
    (accepted : project x frames cell t input = some log)
    (start : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (client : PendingReturns.Client keyed (initial root) (CallbackPrefix.physical log))
    (calls : Nat → Option ReturnProjection.Descriptor) (checked : ReturnProjection.check true calls log) :
    CallbackPrefix.count log ≤ 1 ∧ (CallbackPrefix.count log = 1 ↔
      (ReturnMemory.finalBook (initial root) (CallbackPrefix.physical log)).owners = []) :=
  ReturnMemory.callbacks legal keyed cell t root _ _ start (replay accepted) client (ReturnProjection.completed (ReturnProjection.checked checked))

/-- Two legal client interpretations of the same physical interval. Transferring
    an owned right need not change even one tracker field. -/
def OwnershipAt (x : JMM.Execution) (frames : Frames) (cell t root : Nat) (holders : List Nat) :=
  ∃ input log, ticks input = 0 ∧ project x frames cell t input = some log ∧
    PendingReturns.Client false (initial root) (CallbackPrefix.physical log) ∧
    ReturnProjection.Bound log ∧ (ReturnMemory.finalBook (initial root) (CallbackPrefix.physical log)).owners = holders

theorem invisible_handoff (x : JMM.Execution) (frames : Frames) (cell t a b : Nat)
    (inside : t ≤ x.count) (start : (JMM.trace x).atTime t (.rights cell) = .word 2) (different : a ≠ b) :
    OwnershipAt x frames cell t a [a] ∧ OwnershipAt x frames cell t a [b] ∧
      ¬∃ unique, ∀ holders, OwnershipAt x frames cell t a holders → holders = unique := by
  have keep : OwnershipAt x frames cell t a [a] := by
    refine ⟨[],[],rfl,?_,True.intro,?_,rfl⟩
    · simp [project,ticks,inside,decode]
    · simp [ReturnProjection.Bound,ReturnProjection.Matches]
  let row : Row := ⟨.handoff a b,2⟩
  have pass : OwnershipAt x frames cell t a [b] := by
    refine ⟨[.handoff a b],[.instruction row],rfl,?_,?_,?_,?_⟩
    · simp only [project,ticks,Nat.add_zero,if_pos inside,decode]
      split <;> simp_all [row]
    · exact ⟨.head _,True.intro⟩
    · constructor
      · intro e mem _
        have equal : e = .instruction row := by simpa [List.mem_cons] using mem
        subst e
        exact ⟨row,rfl,.handoff a b⟩
      · intro id seen
        obtain ⟨e,mem,tag⟩ := seen
        have equal : e = .instruction row := by simpa [List.mem_cons] using mem
        subst e
        contradiction
    · simp [row,CallbackPrefix.physical,CallbackPrefix.Event.bytecode,ReturnMemory.finalBook,advance,initial,List.erase]
  refine ⟨keep,pass,?_⟩
  rintro ⟨owners,all⟩
  exact different (List.cons.inj ((all _ keep).trans (all _ pass).symm)).1

/-- Two readers observed four raw units. One CAS debits the first reader. The
    second reader misses, subtracts, closes zero and rearms before dispatch. -/
private def twoReaders : Trace :=
  let event (id pc : Nat) (op : Access) : Joint.Event := ⟨if id = 30 then 10 else id,id,pc,.rights 0,op⟩
  ⟨fun _ => .word 2, fun t => [
    event 30 53 (.add 2 2),
    event 10 6 (.read (.word 4)), event 20 6 (.read (.word 4)),
    event 10 83 (.cas (.word 4) (.word 4) (.word 2) true),
    event 20 83 (.cas (.word 2) (.word 4) (.word 2) false),
    event 20 103 (.add 2 (-2)), event 20 123 (.cas (.word 0) (.word 0) (.word 1) true),
    event 20 201 (.write (.word 2))][t]?⟩

private def labels : Frames := ⟨fun call => if call = 30 then 10 else call,fun _ => false⟩

private def readback := (decode twoReaders labels 0 0
    ([.sync, .handoff 10 20] ++ List.replicate 7 .sync ++ [.dispatch 20])).map Subtype.val

example : readback = some [
    .instruction ⟨.retain 10 1,2⟩, .instruction ⟨.handoff 10 20,4⟩,
    .instruction ⟨.fast 10 10 4,4⟩, .instruction ⟨.fast 20 20 4,2⟩,
    .instruction ⟨.subtract 20 20,2⟩, .instruction ⟨.zeroCAS 20,0⟩,
    .instruction ⟨.rearm,1⟩, .callback 20] := rfl

private def readerPaths : Nat → Option ReturnProjection.Descriptor
  | 10 => some ⟨0,8,10,⟨4,4,0,0⟩⟩
  | 20 => some ⟨1,1,20,⟨4,2,2,0⟩⟩
  | _ => none

-- Both compiled path pairs qualify. Assigning the same callback to the first
-- reader preserves its total count but fails the individual path check.
example : readback.any (ReturnProjection.check true readerPaths) = true := by decide
example : readback.any (fun es => ReturnProjection.check true readerPaths
    (es.map fun e => match e with | .callback _ => .callback 10 | x => x)) = false := by decide

-- An unexpected write cannot disappear into the gaps between two returns.
example : tick ⟨fun _ => .word 2,fun _ => some ⟨0,0,82,.rights 0,.write (.word 2)⟩⟩ labels 0 0 = none := rfl

#print axioms invisible_handoff

#print axioms callbacks
#print axioms completed
end RefTracker.Bridge.CounterDecoder
