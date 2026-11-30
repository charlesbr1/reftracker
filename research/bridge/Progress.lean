import Lifted

namespace RefTracker.Bridge.Progress

/-- Each name is the resolved call event on the caller's symbolic operand stack. -/
structure Method where
  rank : Nat
  budget : Nat
  paths : List Path

def library : String → Option Method
  | "poolInit" => some ⟨0,0,poolInitPaths⟩
  | "poolScoped" => some ⟨4,3,poolScopedPaths⟩
  | "poolWait" => some ⟨0,0,poolWaitPaths⟩
  | "poolThrow" => some ⟨0,0,poolThrowPaths⟩
  | "poolAllocate" => some ⟨0,0,poolAllocatePaths⟩
  | "init Cell" => some ⟨0,0,initCellPaths⟩
  | "init Borrow" => some ⟨0,0,initBorrowPaths⟩
  | "cloneTracker" => some ⟨1,0,cloneTrackerPaths⟩
  | "initTracker" => some ⟨1,0,initTrackerPaths⟩
  | "ensureUnset" => some ⟨0,0,ensureUnsetPaths⟩
  | "setText" => some ⟨1,0,setTextPaths⟩
  | "setLong" => some ⟨1,0,setLongPaths⟩
  | "matches" => some ⟨0,0,matchesPaths⟩
  | "admit" => some ⟨0,2,admitPaths⟩
  | "prepare" => some ⟨1,1,preparePaths⟩
  | "acquire" => some ⟨2,7,probePaths⟩
  | "acquireText" => some ⟨3,7,acquireTextPaths⟩
  | "acquireLong" => some ⟨3,7,acquireLongPaths⟩
  | "retainMany" => some ⟨0,1,ownedPaths⟩
  | "retainOne" => some ⟨1,1,retainOnePaths⟩
  | "retire" => some ⟨0,3,retirePaths⟩
  | "release" => some ⟨1,3,releasePaths⟩
  | "releaseText" => some ⟨2,3,releaseTextPaths⟩
  | "releaseLong" => some ⟨2,3,releaseLongPaths⟩
  | "cleanup" => some ⟨2,3,cleanupPaths⟩
  | "use" => some ⟨3,3,usePaths⟩
  | "borrow" => some ⟨3,3,borrowNewPaths⟩
  | "getBorrow" => some ⟨0,0,getBorrowPaths⟩
  | "closeBorrow" => some ⟨2,3,closeBorrowPaths⟩
  | "tryUseText" => some ⟨4,10,tryUseTextPaths⟩
  | "tryUseLong" => some ⟨4,10,tryUseLongPaths⟩
  | "tryBorrowText" => some ⟨4,10,tryBorrowTextPaths⟩
  | "tryBorrowLong" => some ⟨4,10,tryBorrowLongPaths⟩
  | _ => none

private def kind : Term → String
  | .atom s | .node (.atom s) _ => s
  | _ => ""

-- Count RMWs only. Ordinary volatile loads/stores and external calls have weight zero.
private def rmwCost (k : String) : Nat := if ["faa","cas","or"].contains k then 1 else 0

private def charge (e : Nat × Term) : Nat :=
  let k := kind e.2
  (library k).elim (rmwCost k) Method.budget

private def weight : Path → Nat
  | [] => 0
  | e::es => charge e + weight es

private def checked (m : Method) := m.paths.all fun p =>
  decide (weight p ≤ m.budget) && p.all (fun e =>
    (library (kind e.2)).elim true (fun child => decide (child.rank < m.rank)))

def audited := ["poolInit","poolScoped","poolWait","poolThrow","poolAllocate","init Cell","init Borrow","initTracker","cloneTracker","ensureUnset","setText","setLong",
  "matches","admit","prepare","acquire","acquireText","acquireLong","retainMany","retainOne",
  "retire","release","releaseText","releaseLong","cleanup","use","borrow","getBorrow",
  "closeBorrow","tryUseText","tryUseLong","tryBorrowText","tryBorrowLong"]

private theorem budgets : audited.all (fun s => (library s).elim false checked) := by decide

theorem every_path {s m} (listed : s ∈ audited) (found : library s = some m)
    {p : Path} (belongs : p ∈ m.paths) : weight p ≤ m.budget := by
  have h := List.all_eq_true.mp budgets s listed
  simp [found] at h
  have hc := List.all_eq_true.mp h p belongs
  simp only [Bool.and_eq_true, decide_eq_true_eq] at hc
  exact hc.1

/-- Expanded executions count the caller's atomic operations and all internal callees'.
    A callback or JDK intrinsic is an external leaf with its declared local cost. -/
inductive Run : Path → Nat → Prop
  | done : Run [] 0
  | leaf {e rest cost} (externalCall : library (kind e.2) = none) (tail : Run rest cost) :
      Run (e::rest) (rmwCost (kind e.2) + cost)
  | call {e rest m body entryCost tailCost}
      (listed : kind e.2 ∈ audited) (target : library (kind e.2) = some m)
      (reachable : body ∈ m.paths) (inside : Run body entryCost) (tail : Run rest tailCost) :
      Run (e::rest) (entryCost+tailCost)

private theorem bounded {p c} (r : Run p c) : c ≤ weight p := by
  induction r with
  | done => exact Nat.le_refl _
  | leaf externalCall _ ih => simpa [weight,charge,externalCall] using Nat.add_le_add_left ih _
  | call listed target reachable _ _ within later =>
    have child := every_path listed target reachable
    simpa [weight,charge,target] using Nat.add_le_add (Nat.le_trans within child) later

theorem protocol_rmw_bound {s m p c} (listed : s ∈ audited) (found : library s = some m)
    (belongs : p ∈ m.paths) (executes : Run p c) : c ≤ m.budget :=
  Nat.le_trans (bounded executes) (every_path listed found belongs)

end RefTracker.Bridge.Progress
