import Trace

namespace RefTracker.Bridge.Jvm

/-- Resolved JVM instructions. Operands and code offsets come from the disassembly. -/
structure Row where
  pc : Nat
  opcode : String
  arg : String
  symbol : String

structure Handler where
  start : Nat
  stop : Nat
  target : Nat
  caught : String

inductive Flow where
  | next (stack : List Term) (locals : List (Nat × Term)) (event : Option Term)
  | invoke (stack : List Term) (event : Term) (exception : Option String)
  | fork (condition : String) (operands stack : List Term) (target : Nat)
  | jump (target : Nat)
  | stop (event : Term)

private abbrev a := Term.atom
private def op (name : String) (xs : List Term) := if xs.isEmpty then a name else Term.app name xs
private def ref (n : Nat) := a ("@" ++ toString n)
private def ex (n : Nat) := a ("!" ++ toString n)

-- Method descriptor resolution is separate from operand-stack execution.
structure Call where
  argc : Nat
  name : String
  returns : Bool
  exception : Option String


/-- Intrinsics and tracker calls used by these three classes, keyed by JVM descriptor. -/
def resolve : String → Option Call
  | "Method java/lang/Object.clone:()Ljava/lang/Object;" =>
    some ⟨0, "objectClone", true, some "java/lang/CloneNotSupportedException"⟩
  | "Method java/lang/Object.\"<init>\":()V" =>
    some ⟨0, "init Object", false, none⟩
  | "Method reftracker/RefTracker$Cell.\"<init>\":()V" =>
    some ⟨0, "init Cell", false, none⟩
  | "Method \"<init>\":()V" =>
    some ⟨0, "init Cell", false, none⟩
  | "Method reftracker/RefTracker$Borrow.\"<init>\":(Lreftracker/RefTracker;)V" =>
    some ⟨1, "init Borrow", false, some "java/lang/Error"⟩
  | "Method java/lang/IllegalArgumentException.\"<init>\":(Ljava/lang/String;)V" =>
    some ⟨1, "init IllegalArgumentException", false, none⟩
  | "Method java/lang/IllegalStateException.\"<init>\":(Ljava/lang/String;)V" =>
    some ⟨1, "init IllegalStateException", false, none⟩
  | "Method java/lang/Thread.currentThread:()Ljava/lang/Thread;" =>
    some ⟨0, "thread", true, none⟩
  | "Method reftracker/RefTracker$Cell.admitProbe:()Z" => some ⟨0, "admit", true, none⟩
  | "Method reftracker/RefTracker$Cell.ensureStandby:()V" =>
    some ⟨0, "prepare", false, some "java/lang/Error"⟩
  | "Method acquireById:(Ljava/lang/String;J)Z" =>
    some ⟨2, "acquire", true, some "java/lang/Throwable"⟩
  | "Method acquireReference:(J)Z" =>
    some ⟨1, "acquireLong", true, some "java/lang/Throwable"⟩
  | "Method acquireReference:(Ljava/lang/String;)Z" =>
    some ⟨1, "acquireText", true, some "java/lang/Throwable"⟩
  | "InterfaceMethod java/util/concurrent/BlockingQueue.take:()Ljava/lang/Object;" => some ⟨0,"take",true,some "java/lang/Throwable"⟩
  | "InterfaceMethod java/util/Queue.remove:()Ljava/lang/Object;" => some ⟨0,"remove",true,some "java/lang/Throwable"⟩
  | "InterfaceMethod java/util/Queue.poll:()Ljava/lang/Object;" => some ⟨0,"poll",true,some "java/lang/Throwable"⟩
  | "InterfaceMethod java/util/function/Supplier.get:()Ljava/lang/Object;" => some ⟨0,"allocate",true,some "java/lang/Throwable"⟩
  | "Method reftracker/RefTracker.borrowAcquired:(Lreftracker/RefTracker;)Lreftracker/RefTracker$Borrow;" => some ⟨1,"borrow",true,some "java/lang/Throwable"⟩
  | "Method borrowAcquired:(Lreftracker/RefTracker;)Lreftracker/RefTracker$Borrow;" =>
    some ⟨1, "borrow", true, some "java/lang/Throwable"⟩
  | "Method reftracker/RefTracker.dropAfterFailure:(Lreftracker/RefTracker;Ljava/lang/Throwable;)V"
  | "Method dropAfterFailure:(Lreftracker/RefTracker;Ljava/lang/Throwable;)V" =>
    some ⟨2, "cleanup", false, some "java/lang/Throwable"⟩
  | "Method java/lang/String.equals:(Ljava/lang/Object;)Z" =>
    some ⟨1, "equals", true, none⟩
  | "Method java/lang/Throwable.addSuppressed:(Ljava/lang/Throwable;)V" =>
    some ⟨1, "suppress", false, some "java/lang/Throwable"⟩
  | "InterfaceMethod java/util/function/Consumer.accept:(Ljava/lang/Object;)V" =>
    some ⟨1, "accept", false, some "java/lang/Throwable"⟩
  | "Method java/util/Objects.requireNonNull:(Ljava/lang/Object;Ljava/lang/String;)Ljava/lang/Object;" =>
    some ⟨2, "nonnull", true, some "java/lang/Throwable"⟩
  | "Method matches:(Ljava/lang/String;J)Z" =>
    some ⟨2, "matches", true, some "java/lang/Throwable"⟩
  | "Method release:()V" =>
    some ⟨0, "recycle", false, some "java/lang/Throwable"⟩
  | "Method releaseReference:()V" =>
    some ⟨0, "release", false, some "java/lang/Throwable"⟩
  | "Method reftracker/RefTracker.releaseReference:()V" =>
    some ⟨0, "release", false, some "java/lang/Throwable"⟩
  | "Method requireUnsetId:()V" =>
    some ⟨0, "ensureUnset", false, some "java/lang/Throwable"⟩
  | "Method retainOwnedReferences:(I)Z" =>
    some ⟨1, "retainMany", true, none⟩
  | "Method tryRetire:()Z" =>
    some ⟨0, "retire", true, none⟩
  | "Method useAcquired:(Lreftracker/RefTracker;Ljava/util/function/Consumer;)Z" =>
    some ⟨2, "use", true, some "java/lang/Throwable"⟩
  | "Method java/lang/invoke/VarHandle.compareAndSet:(Lreftracker/RefTracker$Cell;JJ)Z" =>
    some ⟨3, "cas", true, none⟩
  | "Method java/lang/invoke/VarHandle.compareAndSet:(Lreftracker/RefTracker$Cell;Ljava/lang/Void;Lreftracker/RefTracker$Cell;)Z" =>
    some ⟨3, "cas", true, none⟩
  | "Method java/lang/invoke/VarHandle.getAndAdd:(Lreftracker/RefTracker$Cell;J)J" =>
    some ⟨2, "faa", true, none⟩
  | "Method java/lang/invoke/VarHandle.getAndAdd:(Lreftracker/RefTracker$Cell;J)V" =>
    some ⟨2, "faa", false, none⟩
  | "Method java/lang/invoke/VarHandle.getAndBitwiseOr:(Lreftracker/RefTracker$Cell;J)V" =>
    some ⟨2, "or", false, none⟩
  | "Method java/lang/invoke/VarHandle.setVolatile:(Lreftracker/RefTracker$Cell;J)V" =>
    some ⟨2, "set", false, none⟩
  | _ => none

private def effect (r : Row) (stack : List Term) (n : Nat) (name : String)
    (returns : Bool) (exception : Option String := none) : Option Flow := do
  guard (n ≤ stack.length)
  let event := op name (stack.take n).reverse
  return .invoke ((if returns then [ref r.pc] else []) ++ stack.drop n) event exception

private def localOp (r : Row) : Option (Bool × Nat) :=
  match r.opcode with
  | "aload" | "iload" | "lload" => r.arg.toNat?.map (fun n => (true,n))
  | "astore" | "istore" | "lstore" => r.arg.toNat?.map (fun n => (false,n))
  | "aload_0" | "iload_0" | "lload_0" => some (true,0)
  | "aload_1" | "iload_1" | "lload_1" => some (true,1)
  | "aload_2" | "iload_2" | "lload_2" => some (true,2)
  | "aload_3" | "iload_3" | "lload_3" => some (true,3)
  | "astore_0" | "istore_0" | "lstore_0" => some (false,0)
  | "astore_1" | "istore_1" | "lstore_1" => some (false,1)
  | "astore_2" | "istore_2" | "lstore_2" => some (false,2)
  | "astore_3" | "istore_3" | "lstore_3" => some (false,3)
  | _ => none

private def setLocal (i : Nat) (v : Term) : List (Nat × Term) → List (Nat × Term)
  | [] => [(i,v)]
  | (j,w)::rest =>
    if i = j then (i,v)::rest else if i < j then (i,v)::(j,w)::rest
    else (j,w)::setLocal i v rest

private def exec (resolve : String → Option Call) (r : Row)
    (stack : List Term) (locals : List (Nat × Term)) : Option Flow := do
  let next := fun s => Flow.next s locals none
  let s := r.symbol
  let o := r.opcode
  if let some (load, slot) := localOp r then
    if load then return next ((← locals.lookup slot) :: stack)
    let x :: rest := stack | none
    return .next rest (setLocal slot x locals) none
  if o == "lconst_0" || o == "iconst_0" then return next (a "0" :: stack)
  if o == "lconst_1" || o == "iconst_1" then return next (a "1" :: stack)
  if o == "aconst_null" then return next (a "null" :: stack)
  if o == "ldc2_w" && s.startsWith "long " && s.endsWith "l" then
    return next (a ((s.drop 5).dropRight 1) :: stack)
  if o == "ldc" && s.startsWith "String " then return next (a s :: stack)
  if o == "getstatic" then
    let some (_,handle) := [("Field STANDBY:", "STANDBY"), ("Field PINS:", "PINS"), ("Field STARTS:", "STARTS"),
      ("Field reftracker/RefTracker$Cell.RIGHTS:", "RIGHTS"),
      ("Field reftracker/RefTracker$Cell.PINS:", "PINS")].find?
        (fun e => s == e.1 ++ "Ljava/lang/invoke/VarHandle;") | none
    return next (a handle :: stack)
  if o == "getfield" && s.startsWith "Field " then
    return ← effect r stack 1 ("read " ++ s.drop 6) true
  if o == "putfield" && s.startsWith "Field " then
    return ← effect r stack 2 ("write " ++ s.drop 6) false
  if ["invokevirtual","invokestatic","invokeinterface","invokespecial"].contains o then
    let c ← resolve s
    return ← effect r stack (c.argc + (if o == "invokestatic" then 0 else 1))
      c.name c.returns c.exception
  if o == "new" then
    let name ← match s with
      | "class reftracker/RefTracker$Cell" => some "Cell"
      | "class reftracker/RefTracker$Borrow" => some "Borrow"
      | "class java/lang/IllegalArgumentException" => some "IllegalArgumentException"
      | "class java/lang/IllegalStateException" => some "IllegalStateException"
      | _ => none
    return ← effect r stack 0 ("new " ++ name) true
      (if name == "Borrow" || name == "Cell" then some "java/lang/Error" else none)
  if o == "checkcast" && s == "class reftracker/RefTracker" then
    return ← effect r stack 1 "cast RefTracker" true
  if o == "checkcast" && s == "class java/lang/String" then
    return ← effect r stack 1 "cast String" true
  if o == "dup" then return next ((← stack.head?) :: stack)
  if o == "pop" then
    let _ :: rest := stack | none
    return next rest
  if ["lcmp","land","lushr","lsub","lmul"].contains o then
    let y :: x :: rest := stack | none
    return next (op o [x,y] :: rest)
  if o == "i2l" then
    let x :: rest := stack | none
    return next (op o [x] :: rest)
  if o == "return" then
    guard stack.isEmpty
    return .stop (a o)
  if ["ireturn","areturn","athrow"].contains o then
    let [x] := stack | none
    return .stop (op o [x])
  if o == "goto" then return .jump (← r.arg.toNat?)
  if ["ifnull","ifeq","ifne","ifle","iflt","ifge","if_acmpne","if_acmpeq","ifnonnull"].contains o then
    let n := if o.startsWith "if_acmp" then 2 else 1
    guard (n ≤ stack.length)
    return .fork o (stack.take n).reverse (stack.drop n) (← r.arg.toNat?)
  none

private def feasible (branch : String) (xs : List Term) (taken : Bool) : Bool :=
  match branch, xs with
  | "ifeq", [.atom "0"] | "ifne", [.atom "1"] => taken
  | "ifeq", [.atom "1"] | "ifne", [.atom "0"] => !taken
  | _, _ => true

structure Config where
  pc : Nat
  stack : List Term
  locals : List (Nat × Term)

abbrev Edge := Path × Option Config
abbrev Code := Nat → Option (Row × Nat)

/-- Every successor of one instruction, with its guarded events. A terminal edge
    carries the events up to return or propagation out of this method. -/
def successors (code : Code) (handlers : List Handler) (c : Config) : Option (List Edge) := do
  let (r,fall) ← code c.pc
  guard (r.pc = c.pc)
  let go := fun pc stack locals => some (Config.mk pc stack locals)
  let event := fun e => [(r.pc,e)]
  match ← exec resolve r c.stack c.locals with
  | .next st ls e => return [(e.elim [] event, go fall st ls)]
  | .stop e => return [(event e, none)]
  | .jump to => return [([], go to c.stack c.locals)]
  | .fork b xs st to =>
    let branch := fun (take : Bool) (pc : Nat) =>
      if feasible b xs take then
        [(event (op (b ++ (if take then " yes" else " no")) xs), go pc st c.locals)] else []
    return branch true to ++ branch false fall
  | .invoke st e exc =>
    let normal := (event e, go fall st c.locals)
    let some kind := exc | return [normal]
    let failed := [(r.pc,e), (r.pc,op "throws" [ex r.pc])]
    let caught := handlers.find? (fun h => h.start ≤ r.pc && r.pc < h.stop &&
      ["any","Class java/lang/Throwable","Class " ++ kind].contains h.caught)
    return [(failed, caught.map (fun h => ⟨h.target,[ex r.pc],c.locals⟩)), normal]

/-- In close's protected region the VM may deliver an Error before an instruction.
    Handler selection follows table order. Discard the interrupted operand stack
    and keep the frame's locals (JVMS §2.10). -/
def closeSuccessors (code : Code) (hs : List Handler) (c : Config) : Option (List Edge) := do
  let ordinary ← successors code hs c
  let covers := fun (h : Handler) => h.start ≤ c.pc && c.pc < h.stop
  if !hs.any covers then return ordinary
  let handler := hs.find? (fun h => covers h &&
    ["any", "Class java/lang/Throwable", "Class java/lang/Error"].contains h.caught)
  let thrown := ex c.pc
  let target := handler.map (fun h => Config.mk h.target [thrown] c.locals)
  return ([(c.pc, op "throws" [thrown])], target) :: ordinary

/- A finite derivation covers every outgoing edge. Intermediate states cut the
    kernel computation at single instructions, including branches and exceptions. -/
mutual
  inductive Certified (step : Config → Option (List Edge)) : Config → List Path → Prop
    | node {c edges paths} : step c = some edges → Branches step edges paths → Certified step c paths
  inductive Branches (step : Config → Option (List Edge)) : List Edge → List Path → Prop
    | done : Branches step [] []
    | terminal {p es ps} : Branches step es ps → Branches step ((p,none)::es) (p::ps)
    | child {p c es inside rest} : Certified step c inside → Branches step es rest →
        Branches step ((p,some c)::es) (inside.map (fun q => p++q) ++ rest)
end

/-- Operational meaning of a completed path; the certificate is a complete enumeration. -/
inductive Executes (step : Config → Option (List Edge)) : Config → Path → Prop
  | stop {c edges p} : step c = some edges → (p,none) ∈ edges → Executes step c p
  | next {c edges c' p q} : step c = some edges → (p,some c') ∈ edges →
      Executes step c' q → Executes step c (p++q)

private theorem append_member {α} (x : α) (s t : List α) : x ∈ s++t ↔ x ∈ s ∨ x ∈ t := by
  induction s with
  | nil => simp
  | cons a s ih => simp [ih,or_assoc]

private def Follows (step : Config → Option (List Edge)) : Edge → Path → Prop
  | (p, none), q => p = q
  | (p, some c), q => ∃ tail, Executes step c tail ∧ p++tail = q

private theorem exposes {step c edges} (h : step c = some edges) (q : Path) :
    Executes step c q ↔ ∃ e ∈ edges, Follows step e q := by
  constructor
  · intro r
    cases r with
    | stop atStep mem =>
      rw [h] at atStep
      exact ⟨(q,none), (Option.some.inj atStep).symm ▸ mem, rfl⟩
    | @next _ _ child pre tail atStep mem sub =>
      rw [h] at atStep
      exact ⟨(pre,some child), (Option.some.inj atStep).symm ▸ mem, tail, sub, rfl⟩
  · rintro ⟨⟨p, t⟩, mem, use⟩
    cases t with
    | none =>
      change p = q at use
      exact use ▸ .stop h mem
    | some t =>
      obtain ⟨tail, sub, rfl⟩ := use
      exact .next h mem sub

/-- The enumerated paths are exactly the completed executions of the instruction semantics. -/
theorem exact_paths {step c paths} (cert : Certified step c paths) :
    ∀ q, Executes step c q ↔ q ∈ paths := by
  apply Certified.rec (motive_1 := fun c ps _ => ∀ q, Executes step c q ↔ q ∈ ps)
    (motive_2 := fun es ps _ => ∀ q, (∃ e ∈ es, Follows step e q) ↔ q ∈ ps) _ _ _ _ cert
  · intro c es ps eq _ ih q
    exact (exposes eq q).trans (ih q)
  · intro q
    simp
  · intro p es ps _ ih q
    simp only [List.mem_cons, exists_prop, eq_comm (a:=q) (b:=p)]
    rw [← ih q]
    constructor
    · rintro ⟨e, he | he, yes⟩
      · subst e; exact Or.inl yes
      · exact Or.inr ⟨e,he,yes⟩
    · rintro (equal | ⟨e,he,yes⟩)
      · exact ⟨_,Or.inl rfl,equal⟩
      · exact ⟨_,Or.inr he,yes⟩
  · intro p c es inside rest _ _ ia ib q
    simp only [List.mem_cons, append_member, List.mem_map]
    rw [← ib q]
    constructor
    · rintro ⟨e, he | he, yes⟩
      · subst e
        obtain ⟨tail, ex, eq⟩ := yes
        exact Or.inl ⟨_,(ia _).mp ex,eq⟩
      · exact Or.inr ⟨e,he,yes⟩
    · rintro (⟨tail,hm,eq⟩ | ⟨e,he,yes⟩)
      · exact ⟨_,Or.inl rfl,tail,(ia _).mpr hm,eq⟩
      · exact ⟨_,Or.inr he,yes⟩

/-- Deliver one asynchronous failure at the first instruction after a completed
    void pin. The injected value is on the handler stack, as in JVMS 2.10. -/
def faultAfterPin (code : Code) (hs : List Handler) (pin : Nat)
    (locals : List (Nat × Term)) : Option Config := do
  let (ins,next) ← code pin
  guard (ins.opcode == "invokevirtual" &&
    ins.symbol == "Method java/lang/invoke/VarHandle.getAndAdd:(Lreftracker/RefTracker$Cell;J)V")
  let h ← hs.find? (fun h => h.start ≤ next && next < h.stop && h.caught == "any")
  return ⟨h.target,[a "fault"],locals⟩

/-- One execution in which the VM delivers an asynchronous error before pc
    and no handler covers that instruction (JLS 11.1.3, JVMS 2.10). -/
def faultAt (code : Code) (hs : List Handler) (pc : Nat) (c : Config) : Option (List Edge) :=
  if c.pc == pc && (code pc).isSome && !hs.any (fun h => h.start ≤ pc && pc < h.stop) then
    some [([(pc,op "throws" [a "fault"])],none)]
  else successors code hs c

def straight (step : Config → Option (List Edge)) : Nat → Config → Option Path
  | 0, _ => none
  | n+1,c => do
    let [(events,cont)] ← step c | none
    match cont with
    | none => return events
    | some next => return events ++ (← straight step n next)

end RefTracker.Bridge.Jvm
