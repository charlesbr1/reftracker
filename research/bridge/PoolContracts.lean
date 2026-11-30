import Lifted

namespace RefTracker.Bridge.PoolContracts

private def atPC (pc : Nat) (op : String) (args : List String) : Nat × Term :=
  (pc, Term.app op (args.map Term.atom))
private def thrown (pc : Nat) := atPC pc "throws" ["!" ++ toString pc]
private def returned (pc fromPC : Nat) := atPC pc "areturn" ["@" ++ toString fromPC]

/-- Queue and supplier executions remain external, including blocking and failures. -/
theorem queue_calls :
    poolWaitPaths = [[atPC 1 "take" ["stock"],thrown 1],[atPC 1 "take" ["stock"],returned 6 1]] ∧
    poolThrowPaths = [[atPC 1 "remove" ["stock"],thrown 1],[atPC 1 "remove" ["stock"],returned 6 1]] := by
  exact ⟨rfl,rfl⟩

/-- Every outcome after a single poll, including a failed allocator or null check. -/
theorem poll_once :
    let poll := atPC 1 "poll" ["stock"]
    let empty := atPC 8 "ifnull yes" ["@1"]
    let alloc := atPC 14 "allocate" ["allocator"]
    let check := atPC 21 "nonnull" ["@14","String allocator returned null"]
    poolAllocatePaths = [[poll,thrown 1], [poll,empty,alloc,thrown 14],
      [poll,empty,alloc,check,thrown 21], [poll,empty,alloc,check,returned 24 21],
      [poll,atPC 8 "ifnull no" ["@1"],returned 12 1]] := by rfl

/-- Transfer the existing right exactly once to the checked handle constructor. -/
theorem scoped_transfer :
    let check := atPC 3 "nonnull" ["owned","String owned"]
    let cast := atPC 6 "cast RefTracker" ["@3"]
    let make := atPC 9 "borrow" ["@6"]
    poolScopedPaths = [[check,thrown 3],[check,cast,make,thrown 9],[check,cast,make,returned 12 9]] := by rfl

end RefTracker.Bridge.PoolContracts
