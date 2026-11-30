import Contracts
import CheckoutRights

namespace RefTracker.Bridge.JavaReturns
open CheckoutRights

private def args (name : String) (xs : List String) := Term.app name (xs.map Term.atom)
private def has (p : Path) (pc : Nat) (op : Term) := p.contains (pc,op)
private def atSite (p : Path) (pc : Nat) := p.any (fun e => e.1 == pc)
private def actionName : Term → String
  | .node (.atom n) _ | .atom n => n
  | _ => ""

inductive Form where
  | sole | fast (last : Bool) | sub | zero (wins : Bool)
  deriving DecidableEq

def Form.winner : Form → Bool
  | .sole | .fast true | .zero true => true
  | _ => false

def form (p : Path) : Form :=
  if Contracts.shortcut p then .sole
  else if atSite p 103 then
    if atSite p 123 then .zero (has p 126 (args "ifne yes" ["@123"])) else .sub
  else .fast (has p 15 (.app "ifne no" [args "lcmp" ["@6","2"]]))

private def writes (p : Path) := p.filter (fun e => ["cas","faa"].contains (actionName e.2))

private def retireAudit (p : Path) : Bool :=
  let last := has p 15 (.app "ifne no" [args "lcmp" ["@6","2"]])
  let other := has p 15 (.app "ifne yes" [args "lcmp" ["@6","2"]])
  let set := if last then Term.atom "1" else args "lsub" ["@6","2"]
  let cas := (83,Term.app "cas" [.atom "RIGHTS",.atom "@1",.atom "@6",set])
  let sub := (103,args "faa" ["RIGHTS","@1","-2"])
  let zero := (123,args "cas" ["RIGHTS","@1","0","1"])
  let fallback := has p 86 (args "ifeq yes" ["@83"])
  (last != other) && (Contracts.wins p == (form p).winner) &&
    match form p with
    | .sole => last && Contracts.shortcut p && (writes p).isEmpty
    | .fast one => one == last && has p 86 (args "ifeq no" ["@83"]) && writes p == [cas]
    | .sub => fallback && has p 114 (.app "ifne yes" [args "lcmp" ["@103","2"]]) && writes p == [cas,sub]
    | .zero won => fallback && has p 114 (.app "ifne no" [args "lcmp" ["@103","2"]]) &&
      has p 126 (args (if won then "ifne yes" else "ifne no") ["@123"]) && writes p == [cas,sub,zero]

set_option maxRecDepth 16000 in
theorem retirement_sites : retirePaths.all retireAudit := by decide

def dispatches (p : Path) := (p.filter (fun e => actionName e.2 == "recycle")).length

private def parentTrue (p : Path) := has p 4 (args "ifeq no" ["@1"])

private def outerAudit (p : Path) : Bool :=
  let calls := p.filter (fun e => ["retire","recycle"].contains (actionName e.2))
  let nested := (1,args "retire" ["this"])
  let callback := (8,args "recycle" ["this"])
  (calls == (if parentTrue p then [nested,callback] else [nested])) &&
    (parentTrue p != has p 4 (args "ifeq yes" ["@1"])) &&
    (dispatches p == (if parentTrue p then 1 else 0))

/-- Inspect the actual invokevirtual instructions, including paths on which the
    callback throws. No callback handler in releaseReference retries the call. -/
theorem outer_sites : releasePaths.all outerAudit := by decide

/-- Unsigned observations from the snapshot, the first CAS, the fallback FAA
    and the zero CAS. Unexecuted sites do not contribute a row. -/
structure Inputs where
  snap : Nat
  casOld : Nat
  subOld : Nat
  zeroOld : Nat

def obeys (v : Inputs) : Form → Prop
  | .sole => v.snap = 2
  | .fast last => v.casOld = v.snap ∧ last = decide (v.snap = 2)
  | .sub => v.casOld ≠ v.snap ∧ v.subOld ≠ 2
  | .zero won => v.casOld ≠ v.snap ∧ v.subOld = 2 ∧ won = decide (v.zeroOld = 0)

def rows (owner id : Nat) (v : Inputs) (f : Form) : List Row :=
  let cas : Row := ⟨.fast owner id v.snap,v.casOld⟩
  let sub : Row := ⟨.subtract owner id,v.subOld⟩
  match f with
  | .sole => [⟨.shortcut owner id,v.snap⟩]
  | .fast _ => [cas]
  | .sub => [cas,sub]
  | .zero _ => [cas,sub,⟨.zeroCAS id,v.zeroOld⟩]

/-- The JVM returns the value produced by this invocation of tryRetire to its
    caller and executes the corresponding conditional branch in the parent. -/
structure Call where
  parent : Path
  child : Path
  owner : Nat
  id : Nat
  input : Inputs
  outer : parent ∈ releasePaths
  inner : child ∈ retirePaths
  returned : parentTrue parent = Contracts.wins child
  branches : obeys input (form child)

def Call.actions (c : Call) := rows c.owner c.id c.input (form c.child)

private theorem form_sum (owner id) (v) (f : Form) (ok : obeys v f) :
    total (fun r => (elected r).length) (rows owner id v f) = (if f.winner then 1 else 0) ∧
    total openedDebt (rows owner id v f) = total attempted (rows owner id v f) := by
  cases f with
  | sole => exact ⟨rfl,rfl⟩
  | fast b => obtain ⟨eq,rfl⟩ := ok; by_cases h : v.snap = 2 <;> simp [rows,total,elected,openedDebt,attempted,eq,h,Form.winner]
  | sub => obtain ⟨miss,other⟩ := ok; simp [rows,total,elected,openedDebt,attempted,miss,other,Form.winner]
  | zero b =>
    obtain ⟨miss,last,rfl⟩ := ok
    by_cases h : v.zeroOld = 0 <;> simp [rows,total,elected,openedDebt,attempted,miss,last,h,Form.winner]

theorem call_counts (c : Call) :
    dispatches c.parent = total (fun r => (elected r).length) c.actions ∧
    total openedDebt c.actions = total attempted c.actions := by
  have inner := List.all_eq_true.mp retirement_sites c.child c.inner
  have outer := List.all_eq_true.mp outer_sites c.parent c.outer
  simp only [retireAudit,Bool.and_eq_true,beq_iff_eq] at inner
  simp only [outerAudit,Bool.and_eq_true,beq_iff_eq] at outer
  obtain ⟨count,debt⟩ := form_sum c.owner c.id c.input (form c.child) c.branches
  exact ⟨outer.2.trans (by rw [c.returned,inner.1.2]; exact count.symm),debt⟩

/-- Interleave per-invocation instruction streams without reordering either
    strand. A parent may enter its callback after arbitrarily many other steps. -/
inductive Merge {α : Type} : List α → List α → List α → Prop
  | nil : Merge [] [] []
  | left {xs ys zs} (x) : Merge xs ys zs → Merge (x::xs) ys (x::zs)
  | right {xs ys zs} (y) : Merge xs ys zs → Merge xs (y::ys) (y::zs)

theorem merged_total (f) {xs ys zs} (m : Merge xs ys zs) :
    total f zs = total f xs + total f ys := by
  induction m <;> simp_all [total] <;> omega

/-- Other actions cannot debit a return or dispatch its callback. The credit
    instructions use the same PCs and operands as the compiled retain/probe. -/
inductive Work : Op → Prop
  | handoff (a b) : Work (.handoff a b)
  | retain (a k : Nat) (p : Path) (belongs : p ∈ ownedPaths)
      (atPC : has p 53 (Term.app "faa" [.atom "RIGHTS",.atom "@21",
        .app "lmul" [.atom "2",args "i2l" ["additional"]]])) : Work (.retain a k)
  | probe (a : Nat) (p : Path) (belongs : p ∈ probePaths)
      (atPC : has p 161 (args "faa" ["RIGHTS","@1","2"])) : Work (.probe a)
  | rearm (p : Path) (belongs : p ∈ retirePaths)
      (atPC : has p 201 (args "set" ["RIGHTS","@1","2"])) : Work .rearm
  | skip : Work .skip

/-- Each completed dynamic release supplies its actual parent and child paths
    once. The callback count comes from the parent's invokevirtual instructions. -/
inductive Calls : List Row → Nat → Prop
  | nil : Calls [] 0
  | work {rs n} (r : Row) (allowed : Work r.op) : Calls rs n → Calls (r::rs) n
  | invocation {rs out n} (c : Call) (other : Calls rs n) (order : Merge c.actions rs out) :
      Calls out (dispatches c.parent+n)

theorem dispatch_balance {rs n} (calls : Calls rs n) :
    n = total (fun r => (elected r).length) rs ∧ total openedDebt rs = total attempted rs := by
  induction calls with
  | nil => exact ⟨rfl,rfl⟩
  | work row allowed _ ih =>
    obtain ⟨op,w⟩ := row
    cases allowed <;> simpa [total,elected,openedDebt,attempted] using ih
  | invocation c _ order ih =>
    obtain ⟨count,debt⟩ := call_counts c
    simp only [merged_total _ order,←count,debt,←ih.1,ih.2,true_and]

theorem last_return {keyed root rs out final n} (run : Run keyed (initial root) 2 rs out final)
    (calls : Calls rs n) :
    n ≤ 1 ∧ (n = 1 ↔ out.owners = []) := by
  obtain ⟨good,winners,pending⟩ := balances run (start _ _)
  obtain ⟨num,paired⟩ := dispatch_balance calls
  simp only [initial,List.length_nil,Nat.zero_add,←num,paired] at winners pending
  have paid : out.pending = [] := by cases eq : out.pending <;> simp_all <;> omega
  cases good with
  | live z _ _ owed =>
    simp [z] at winners
    exact ⟨by omega,⟨by omega,fun empty => (owed empty paid).elim⟩⟩
  | retired once empty _ => exact ⟨by omega,⟨fun _ => empty,fun _ => by omega⟩⟩

#print axioms last_return
end RefTracker.Bridge.JavaReturns
