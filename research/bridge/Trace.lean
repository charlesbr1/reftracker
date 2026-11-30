import Lean

namespace RefTracker.Bridge

/-- Symbolic JVM operands. An @N atom is the result of the effect at bytecode offset N. -/
inductive Term where
  | atom (value : String)
  | node (left right : Term)
  deriving Inhabited, Repr, BEq

def Term.app (operation : String) (args : List Term) : Term :=
  .node (.atom operation) (args.foldr Term.node (.atom "[]"))

abbrev Path := List (Nat × Term)
abbrev Word := BitVec 64

inductive OwnedResult where
  | negative | refused | noop | credit (cell : Nat) (delta : Word)
  deriving Repr, DecidableEq

end RefTracker.Bridge
