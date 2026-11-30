import Lifted

namespace RefTracker.Bridge.Contracts

private abbrev a := Term.atom
private abbrev op := Term.app
private abbrev self := a "this"
private abbrev item := a "item"
private def name : Term → String
  | .atom n | .node (.atom n) _ => n
  | _ => ""
private def terms (p : Path) := p.map Prod.snd
private def named (p : Path) (n : String) := (terms p).filter (fun x => name x == n)
private def has (p : Path) (pc : Nat) (x : Term) := p.contains (pc,x)
private def atSite (p : Path) (pc : Nat) (n : String) :=
  p.any (fun e => e.1 == pc && name e.2 == n)
private def called (p : Path) (n : String) := !(named p n).isEmpty
private def ret (p : Path) (n : String) := called p n
private def args (n : String) (xs : List String) := op n (xs.map a)

-- Changing an operand (including the owner of a release) changes the certificate.
theorem construct_and_prepare :
    initCellPaths.all (fun p => terms p == [op "init Object" [self],
      args "write rights:J" ["this","2"], a "return"]) &&
    initTrackerPaths.all (fun p => has p 5 (a "new Cell") &&
      if ret p "return" then has p 9 (args "init Cell" ["@5"]) &&
        has p 12 (args "write current:Lreftracker/RefTracker$Cell;" ["this","@5"])
      else !called p "write current:Lreftracker/RefTracker$Cell;") &&
    preparePaths.all (fun p => has p 1 (args "read standby:Lreftracker/RefTracker$Cell;" ["this"]) &&
      if called p "cas" then has p 4 (args "ifnonnull no" ["@1"]) &&
        has p 12 (a "new Cell") && has p 16 (args "init Cell" ["@12"]) &&
        named p "cas" == [args "cas" ["STANDBY","this","null","@12"]]
      else !ret p "return" || has p 4 (args "ifnonnull yes" ["@1"])) := by decide

private def onlyIf (p : Path) (n : String) (condition : Bool) (effect : Term) :=
  named p n == (if condition then [effect] else [])

theorem forwarding :
    retainOnePaths.all (fun p => terms p == [args "retainMany" ["this","1"],args "ireturn" ["@2"]]) &&
    acquireLongPaths.all (fun p => has p 3 (args "acquire" ["this","null","number"]) &&
      (!ret p "ireturn" || has p 6 (args "ireturn" ["@3"]))) &&
    acquireTextPaths.all (fun p => has p 4 (args "nonnull" ["text","String expectedId"]) &&
      onlyIf p "acquire" (!atSite p 4 "throws") (args "acquire" ["this","@7","0"]) &&
      (!called p "acquire" || has p 7 (args "cast String" ["@4"])) &&
      (!ret p "ireturn" || has p 14 (args "ireturn" ["@11"]))) &&
    releasePaths.all (fun p => has p 1 (args "retire" ["this"]) &&
      onlyIf p "recycle" (has p 4 (args "ifeq no" ["@1"])) (args "recycle" ["this"])) &&
    releaseTextPaths.all (fun p => onlyIf p "release"
      (has p 1 (args "ifnull yes" ["text"]) ||
       (has p 6 (args "read id:Ljava/lang/String;" ["this"]) &&
        has p 9 (args "equals" ["text","@6"]) && has p 12 (args "ifeq no" ["@9"])))
      (args "release" ["this"])) &&
    releaseLongPaths.all (fun p => has p 3 (args "matches" ["this","null","number"]) &&
      onlyIf p "release" (has p 6 (args "ifeq no" ["@3"])) (args "release" ["this"])) := by decide

/-- Winning retirement and successful completion of application recycling are distinct
    events. A failing invocation can propagate immediately after the winning return. -/
theorem failed_recycle_path : releasePaths.contains [
    (1,args "retire" ["this"]), (4,args "ifeq no" ["@1"]),
    (8,args "recycle" ["this"]), (8,args "throws" ["!8"])] := by decide

private def useEntry (method : String) (p : Path) :=
  has p 3 (args "nonnull" ["action","String action"]) &&
  onlyIf p method (!atSite p 3 "throws") (args method ["item","key"]) &&
  onlyIf p "use" (has p 12 (args "ifne yes" ["@9"])) (args "use" ["item","action"]) &&
  (!ret p "ireturn" || (if called p "use" then has p 22 (args "ireturn" ["@19"])
    else has p 12 (args "ifne no" ["@9"]) && has p 16 (args "ireturn" ["0"])))

private def borrowEntry (method : String) (p : Path) :=
  has p 2 (args method ["item","key"]) &&
  onlyIf p "borrow" (has p 5 (args "ifne yes" ["@2"])) (args "borrow" ["item"]) &&
  (!ret p "areturn" || (if called p "borrow" then has p 14 (args "areturn" ["@11"])
    else has p 5 (args "ifne no" ["@2"]) && has p 9 (args "areturn" ["null"])))

theorem scoped_entries :
    tryUseTextPaths.all (useEntry "acquireText") && tryUseLongPaths.all (useEntry "acquireLong") &&
    tryBorrowTextPaths.all (borrowEntry "acquireText") && tryBorrowLongPaths.all (borrowEntry "acquireLong") := by decide

/-- Count the release attempt even when application cleanup itself throws. -/
theorem scoped_returns :
    usePaths.all (fun p => named p "accept" == [args "accept" ["action","item"]] &&
      onlyIf p "cleanup" (atSite p 2 "throws") (args "cleanup" ["item","!2"]) &&
      onlyIf p "release" (!atSite p 2 "throws") (args "release" ["item"]) &&
      (!ret p "athrow" || has p 17 (args "athrow" ["!2"]))) &&
    cleanupPaths.all (fun p => named p "release" == [args "release" ["item"]] &&
      onlyIf p "suppress" (has p 10 (args "if_acmpeq no" ["!1","exception"]))
        (args "suppress" ["exception","!1"])) &&
    borrowNewPaths.all (fun p =>
      if ret p "areturn" then has p 0 (a "new Borrow") && has p 5 (args "init Borrow" ["@0","item"]) &&
        has p 8 (args "areturn" ["@0"]) && !called p "cleanup"
      else if atSite p 0 "throws" then named p "cleanup" == [args "cleanup" ["item","!0"]]
      else atSite p 5 "throws" && named p "cleanup" == [args "cleanup" ["item","!5"]]) := by decide

private def ownerRead := args "read owner:Ljava/lang/Thread;" ["this"]

theorem borrow_ownership :
    initBorrowPaths.all (fun p => has p 6 (args "write item:Lreftracker/RefTracker;" ["this","item"]) &&
      has p 10 (a "thread") && has p 13 (args "write owner:Ljava/lang/Thread;" ["this","@10"])) &&
    getBorrowPaths.all (fun p => has p 1 ownerRead && has p 4 (a "thread") &&
      (ret p "areturn" == has p 7 (args "if_acmpeq yes" ["@1","@4"])) &&
      (!ret p "areturn" || (has p 21 (args "read item:Lreftracker/RefTracker;" ["this"]) &&
        has p 24 (args "areturn" ["@21"])))) &&
    closeBorrowPaths.all (fun p => has p 1 ownerRead &&
      onlyIf p "release" (!called p "cleanup" && has p 6 (args "ifnonnull yes" ["@1"]) &&
        has p 11 (a "thread") && has p 14 (args "if_acmpeq yes" ["@1","@11"]))
        (args "release" ["@28"]) &&
      (!called p "release" || (has p 28 (args "read item:Lreftracker/RefTracker;" ["this"]) &&
        has p 39 (args "write item:Lreftracker/RefTracker;" ["this","null"]) &&
        has p 34 (args "write owner:Ljava/lang/Thread;" ["this","null"]) && atSite p 59 "release"))) := by decide

theorem set_key :
    ensureUnsetPaths.all (fun p => ret p "return" ==
      (has p 1 (args "read id:Ljava/lang/String;" ["this"]) && has p 4 (args "ifnonnull no" ["@1"]) &&
       has p 8 (args "read numericId:J" ["this"]) &&
       has p 13 (op "ifne no" [args "lcmp" ["@8","0"]]) &&
       has p 17 (args "read zeroId:Z" ["this"]) && has p 20 (args "ifeq yes" ["@17"]))) &&
    setTextPaths.all (fun p => has p 1 (args "ensureUnset" ["this"]) &&
      onlyIf p "write id:Ljava/lang/String;" (ret p "return") (args "write id:Ljava/lang/String;" ["this","@11"]) &&
      (!ret p "return" || (has p 8 (args "nonnull" ["text","String key"]) && has p 11 (args "cast String" ["@8"])))) &&
    setLongPaths.all (fun p => has p 1 (args "ensureUnset" ["this"]) &&
      onlyIf p "write numericId:J" (has p 7 (op "ifne yes" [args "lcmp" ["number","0"]]))
        (args "write numericId:J" ["this","number"]) &&
      onlyIf p "write zeroId:Z" (has p 7 (op "ifne no" [args "lcmp" ["number","0"]]))
        (args "write zeroId:Z" ["this","1"])) := by decide

private def compareAt (p : Path) (pc : Nat) (branch x y : String) :=
  has p pc (op branch [args "lcmp" [x,y]])

/-- Exact path of the zero-RMW return. Equality to this trace checks the
    operands, branch outcomes, read order, and the absence of any writes or calls. -/
def solePath : Path := [
  (1, args "read current:Lreftracker/RefTracker$Cell;" ["this"]),
  (6, args "read reftracker/RefTracker$Cell.rights:J" ["@1"]),
  (15, op "ifne no" [args "lcmp" ["@6","2"]]),
  (27, args "ifeq no" ["1"]),
  (31, args "read id:Ljava/lang/String;" ["this"]),
  (34, args "ifnonnull no" ["@31"]),
  (38, args "read numericId:J" ["this"]),
  (43, op "ifne no" [args "lcmp" ["@38","0"]]),
  (47, args "read zeroId:Z" ["this"]),
  (50, args "ifne no" ["@47"]),
  (54, args "read reftracker/RefTracker$Cell.pins:J" ["@1"]),
  (59, op "ifne no" [args "lcmp" ["@54","0"]]),
  (63, args "ireturn" ["1"])]

set_option maxRecDepth 16000 in
theorem sole_unkeyed_path : retirePaths.contains solePath &&
    retirePaths.all (fun p => atSite p 63 "ireturn" == (p == solePath)) := by decide

def shortcut (p : Path) := p == solePath

private def fastClose (p : Path) :=
  compareAt p 15 "ifne no" "@6" "2" &&
  has p 83 (args "cas" ["RIGHTS","@1","@6","1"]) && has p 86 (args "ifeq no" ["@83"])

private def slowClose (p : Path) :=
  has p 86 (args "ifeq yes" ["@83"]) && has p 103 (args "faa" ["RIGHTS","@1","-2"]) &&
  compareAt p 114 "ifne no" "@103" "2" && has p 123 (args "cas" ["RIGHTS","@1","0","1"]) &&
  has p 126 (args "ifne yes" ["@123"])

private def closeEffects (p : Path) :=
  let wins := fastClose p || slowClose p
  let reuse := compareAt p 171 "ifeq yes" "@166" "0"
  let detach := compareAt p 171 "ifeq no" "@166" "0"
  let pins := args "read reftracker/RefTracker$Cell.pins:J" ["@1"]
  has p 1 (args "read current:Lreftracker/RefTracker$Cell;" ["this"]) &&
  has p 6 (args "read reftracker/RefTracker$Cell.rights:J" ["@1"]) &&
  (named p "ireturn" == [args "ireturn" [if shortcut p || wins then "1" else "0"]]) &&
  (wins == (reuse || detach)) &&
  (named p "read reftracker/RefTracker$Cell.pins:J" ==
    (if has p 54 pins then [pins] else []) ++ (if wins then [pins] else [])) &&
  (!wins || has p 166 pins) &&
  onlyIf p "set" reuse (args "set" ["RIGHTS","@1","2"]) &&
  onlyIf p "write current:Lreftracker/RefTracker$Cell;" detach
    (args "write current:Lreftracker/RefTracker$Cell;" ["this","@175"]) &&
  (!detach || (has p 175 (args "read reftracker/RefTracker$Cell.standby:Lreftracker/RefTracker$Cell;" ["@1"]) &&
    has p 182 (args "write reftracker/RefTracker$Cell.standby:Lreftracker/RefTracker$Cell;" ["@1","null"])))

/- Every successful retirement took the guarded shortcut or one of the two
    winning CAS elections. Only the elections lead to rearming or detachment. -/
set_option maxRecDepth 16000 in
theorem retirement_election : retirePaths.all closeEffects := by decide

def wins (p : Path) := (named p "ireturn" == [args "ireturn" ["1"]])
def site (p : Path) (pc : Nat) :=
  (pc == 83 && fastClose p) || (pc == 123 && slowClose p)

set_option maxRecDepth 16000 in
theorem winning_site {p : Path} (path : p ∈ retirePaths) (won : wins p) :
    shortcut p = true ∨ site p 83 = true ∨ site p 123 = true := by
  have all : retirePaths.all
      (fun q => !wins q || (shortcut q || (site q 83 || site q 123))) = true := by
    decide
  have cert := List.all_eq_true.mp all p path
  simpa [won] using cert

/-- Only tickets in [0, 2^62) authorize a pin. Inspect both the preliminary
    volatile read and the value returned by the atomic increment under contention. -/
private def ticketEffects (p : Path) :=
  let pre := compareAt p 8 "iflt no" "@1" "0" && compareAt p 16 "ifge no" "@1" "4611686018427387904"
  let ordinary := compareAt p 31 "iflt no" "@24" "0" && compareAt p 39 "ifge no" "@24" "4611686018427387903"
  let last := compareAt p 59 "ifne no" "@24" "4611686018427387903"
  has p 1 (args "read starts:J" ["this"]) &&
  onlyIf p "faa" pre (args "faa" ["STARTS","this","1"]) &&
  onlyIf p "or" (!ordinary) (args "or" ["PINS","this","-9223372036854775808"]) &&
  (named p "ireturn" == [args "ireturn" [if pre && (ordinary || last) then "1" else "0"]])

theorem ticket_gate : admitPaths.all ticketEffects := by decide

private def probeEffects (p : Path) :=
  let pin := args "faa" ["PINS","@1","1"]
  let unpin := args "faa" ["PINS","@1","-1"]
  let credit := args "faa" ["RIGHTS","@1","2"]
  let adds := has p 161 credit
  let marks := compareAt p 170 "ifne no" "@161" "0"
  let openWord := has p 190 (op "ifne no" [op "lcmp" [args "land" ["@161","1"],a "0"]])
  (has p 38 pin == (has p 19 (args "prepare" ["@1"]) && has p 24 (args "admit" ["@1"]) &&
    has p 27 (args "ifne yes" ["@24"]))) &&
  (named p "faa" == (if has p 38 pin then (if adds then [pin,credit,unpin] else [pin,unpin]) else [])) &&
  onlyIf p "or" marks (args "or" ["PINS","@1","-9223372036854775808"]) &&
  (!adds || (has p 43 (args "read reftracker/RefTracker$Cell.pins:J" ["@1"]) &&
    has p 54 (op "ifle yes" [op "lcmp" [args "land" ["@43","9223372036854775807"],a "2147483647"]]) &&
    has p 111 (args "read reftracker/RefTracker$Cell.rights:J" ["@1"]) &&
    has p 122 (op "ifne no" [op "lcmp" [args "land" ["@111","1"],a "0"]]) &&
    has p 133 (op "iflt yes" [op "lcmp" [args "lushr" ["@111","1"],a "4294967295"]]))) &&
  (!ret p "ireturn" || named p "ireturn" == [args "ireturn" [if adds && openWord then "1" else "0"]])

/-- Check the full ordered list of additions, the revival mark and the returned status. -/
theorem probe_accounting : probePaths.all probeEffects := by decide

#print axioms retirement_election
#print axioms sole_unkeyed_path
#print axioms probe_accounting

end RefTracker.Bridge.Contracts
