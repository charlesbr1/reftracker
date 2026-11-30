import Lifted

namespace RefTracker.Bridge.CloneState

private def args (name : String) (xs : List String) := Term.app name (xs.map Term.atom)

-- Under the JVM contracts, @0 is the newly allocated cell and @12 is the
-- checked cast of the new object returned by Object.clone. Neither is 'this'.
private def allocate : Path := [(0,.atom "new Cell"), (4,args "init Cell" ["@0"])]
private def copy : Path := allocate ++ [(9,args "objectClone" ["this"])]
private def ready : Path := copy ++ [
  (12,args "cast RefTracker" ["@9"]),
  (18,args "write current:Lreftracker/RefTracker$Cell;" ["@12","@0"]),
  (23,args "write id:Ljava/lang/String;" ["@12","null"]),
  (28,args "write numericId:J" ["@12","0"]), (33,args "write zeroId:Z" ["@12","0"]),
  (37,args "areturn" ["@12"])]

/-- The only successful lifted path assigns an independent cell and erases all
    key representations before returning the copy. Both failure paths are terminal. -/
theorem clone_paths : cloneTrackerPaths == [
    [(0,.atom "new Cell"),(0,args "throws" ["!0"])],
    copy ++ [(9,args "throws" ["!9"])], ready] := by decide

end RefTracker.Bridge.CloneState
