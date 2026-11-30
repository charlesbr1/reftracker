import Lifted

namespace RefTracker.Bridge.Values

structure Input where
  text : Option String
  number : Word
  additional : Int
  current : Nat
  read : Nat → Word
  fields : CheckoutKey.Fields

inductive V where
  | self | rightsHandle | exception | message
  | cell (v : Nat) | text (v : Option String) | bool (v : Bool)
  | word (v : Word) | int (v : Int) | compare (x y : Word)
  deriving Inhabited

abbrev Env := List (String × V)

private def literal (i : Input) (env : Env) (s : String) : Option V :=
  match s with
  | "this" => some .self
  | "RIGHTS" => some .rightsHandle
  | "text" => some (.text i.text)
  | "number" => some (.word i.number)
  | "additional" => some (.int i.additional)
  | "String Negative number of additional rights" => some .message
  | _ => if s.startsWith "@" then env.lookup s else s.toInt?.map (fun n => .word (BitVec.ofInt 64 n))

private def value (i : Input) (env : Env) : Term → Option V
  | .atom s => literal i env s
  | .node (.atom "i2l") (.node x (.atom "[]")) => do
    let .int n ← value i env x | none
    return .word (BitVec.ofInt 64 n)
  | .node (.atom s) (.node x (.node y (.atom "[]"))) => do
    let .word a ← value i env x | none
    let .word b ← value i env y | none
    match s with
    | "lcmp" => return .compare a b
    | "lmul" => return .word (a*b)
    | "lsub" => return .word (a-b)
    | "lushr" => return .word (a >>> (b.toNat % 64))
    | _ => none
  | _ => none

inductive Result where
  | bool (x : Bool) | owned (x : OwnedResult)
  deriving DecidableEq

private def argList : Term → Option (List Term)
  | .atom "[]" => some []
  | .node a b => (argList b).map (a :: ·)
  | _ => none

private def parts : Term → Option (String × List Term)
  | .atom s => some (s,[])
  | .node (.atom s) xs => (argList xs).map (s,·)
  | _ => none

private def guardValue (s : String) : List V → Option Bool
  | [.text x] => if s == "ifnull" then some x.isNone else none
  | [.compare a b] => match s with
    | "ifne" => some (a != b)
    | "ifeq" => some (a == b)
    | "ifle" => some (decide (a.toInt ≤ b.toInt))
    | _ => none
  | [.int x] => match s with
    | "ifne" => some (decide (x ≠ 0))
    | "ifge" => some (decide (0 ≤ x))
    | _ => none
  | _ => none

private def toBool : V → Option Bool
  | .bool b => some b
  | .word w => if w = 0 then some false else if w = 1 then some true else none
  | _ => none

/-- Interpret the guards, actual receivers and arithmetic of one extracted path.
    Track the delta at the atomic update separately from the earlier volatile read. -/
private def run (i : Input) (key : Bool) : Path → Env → Option (Nat × Word) → List Bool → Option (List Bool × Result)
  | [], _, _, _ => none
  | (pc,t)::rest, env, credit, tests => do
    let (s,raw) ← parts t
    let xs ← raw.mapM (value i env)
    let go := fun v => run i key rest (("@"++toString pc,v)::env) credit tests
    if let [branch,direction] := s.splitOn " " then
      if direction == "yes" || direction == "no" then
        let actual ← guardValue branch xs
        let pass := if direction == "yes" then actual else !actual
        return ← run i key rest env credit (pass::tests)
    match s,xs with
    | "read id:Ljava/lang/String;", [.self] => go (.text i.fields.text)
    | "read zeroId:Z", [.self] => go (.bool i.fields.zero)
    | "read numericId:J", [.self] => go (.word i.fields.number)
    | "read current:Lreftracker/RefTracker$Cell;", [.self] => go (.cell i.current)
    | "read reftracker/RefTracker$Cell.rights:J", [.cell c] => go (.word (i.read c))
    | "equals", [.text (some x),.text y] => go (.bool (decide (some x = y)))
    | "new IllegalArgumentException", [] => go .exception
    | "init IllegalArgumentException", [.exception,.message] => run i key rest env credit tests
    | "athrow", [.exception] => if rest.isEmpty && !key && credit.isNone then some (tests,.owned .negative) else none
    | "faa", [.rightsHandle,.cell c,.word d] =>
      if !key && credit.isNone then run i key rest env (some (c,d)) tests else none
    | "ireturn", [x] =>
      guard rest.isEmpty
      let ok ← toBool x
      if key then return (tests,.bool ok)
      match credit with
      | none => return (tests,.owned (if ok then .noop else .refused))
      | some (c,d) => if ok then some (tests,.owned (.credit c d)) else none
    | _,_ => none

private def passed : List Bool → Bool
  | [] => true
  | x::xs => x && passed xs

private def enabled (opt : Option (List Bool × Result)) := do
    let (tests,r) ← opt
    if passed tests then some r else none

private def choose (candidates : List (Option (List Bool × Result))) := candidates.findSome? enabled

def executePaths (i : Input) (key : Bool) (paths : List Path) :=
  choose (paths.map (fun p => run i key p [] none []))

private def keyCases (i : Input) : List (Option (List Bool × Result)) :=
  let absent := i.text.isNone
  let numeric := i.number != 0
  let unequal := i.fields.number != i.number
  [some ([unequal,numeric,absent],.bool false),
   some ([!unequal,numeric,absent],.bool true),
   some ([!numeric,absent],.bool i.fields.zero),
   i.text.map (fun x => ([!absent],.bool (decide (some x = i.fields.text))))]

private def batchCases (i : Input) : List (Option (List Bool × Result)) :=
  let arg := BitVec.ofInt 64 i.additional
  let accepted := decide ((i.read i.current >>> 1).toInt ≤ ((4294967295 : Word) - arg).toInt)
  let positive := decide (0 ≤ i.additional)
  let nonzero := decide (i.additional ≠ 0)
  [some ([accepted,nonzero,positive],.owned (.credit i.current (2*arg))),
   some ([!accepted,nonzero,positive],.owned .refused),
   some ([!nonzero,positive],.owned .noop),some ([!positive],.owned .negative)]

private theorem key_paths (i : Input) :
    matchesPaths.map (fun p => run i true p [] none []) = keyCases i := by
  cases i with
  | mk t n k c read f =>
    cases t <;> rfl

private theorem batch_paths (i : Input) :
    ownedPaths.map (fun p => run i false p [] none []) = batchCases i := by rfl

/-- Compare the executable function emitted by the translator against independent
    evaluation of the replay-certified paths for every possible input. -/
theorem key_equivalence (i : Input) :
    executePaths i true matchesPaths = (matchesJava i.text i.number i.fields).map Result.bool := by
  unfold executePaths
  rw [key_paths]
  cases i with
  | mk t n k c read f =>
    cases t <;> by_cases zero : n = 0 <;> by_cases same : f.number = n <;>
      simp [keyCases, choose, enabled, matchesJava, List.findSome?, passed, zero, same, bne] <;> simp_all

theorem batch_equivalence (i : Input) :
    executePaths i false ownedPaths =
      (ownedJava i.additional i.current i.read).map Result.owned := by
  unfold executePaths
  rw [batch_paths]
  by_cases neg : 0 ≤ i.additional <;> by_cases zero : i.additional = 0 <;>
    by_cases room : (i.read i.current >>> 1).toInt ≤ ((4294967295 : Word) - BitVec.ofInt 64 i.additional).toInt <;>
    simp [batchCases,choose,enabled,ownedJava,List.findSome?,passed,neg,zero,room] <;> simp_all

/-- Exactly one feasible result for each input, independent of path enumeration order. -/
theorem key_unique (i : Input) :
    (((matchesPaths.map (fun p => run i true p [] none [])).filterMap enabled).length = 1) := by
  rw [key_paths]
  cases i with
  | mk t n k c read f =>
    cases t <;> by_cases zero : n = 0 <;> by_cases same : f.number = n <;>
      simp [keyCases,enabled,List.filterMap,passed,zero,same,bne] <;> simp_all

theorem batch_unique (i : Input) :
    (((ownedPaths.map (fun p => run i false p [] none [])).filterMap enabled).length = 1) := by
  rw [batch_paths]
  by_cases pos : 0 ≤ i.additional <;> by_cases zero : i.additional = 0 <;>
    by_cases room : (i.read i.current >>> 1).toInt ≤ ((4294967295 : Word) - BitVec.ofInt 64 i.additional).toInt <;>
    simp [batchCases,enabled,List.filterMap,passed,pos,zero,room] <;> simp_all

#print axioms key_equivalence
#print axioms batch_equivalence

end RefTracker.Bridge.Values
