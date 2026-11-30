import Lean

namespace RefTracker.CheckoutKey

inductive Key where
  | text (s : String)
  | number (n : BitVec 64)
  deriving DecidableEq

structure Fields where
  text : Option String
  number : BitVec 64
  zero : Bool

def encode : Option Key → Fields
  | none => ⟨none, 0, false⟩
  | some (.text s) => ⟨some s, 0, false⟩
  | some (.number n) => ⟨none, n, decide (n = 0)⟩

/-- A query reads just one volatile field, selected by its immutable argument. -/
def accepts (f : Fields) : Key → Prop
  | .text s => f.text = some s
  | .number n => if n = 0 then f.zero = true else f.number = n

theorem accepts_iff (live : Option Key) (query : Key) :
    accepts (encode live) query ↔ live = some query := by
  cases live with
  | none =>
    cases query with
    | text => simp [accepts, encode]
    | number n => by_cases z : n = 0 <;> simp_all [accepts, encode, eq_comm]
  | some key =>
    cases query with
    | text s => cases key <;> simp [accepts, encode]
    | number n =>
      by_cases z : n = 0 <;> cases key <;> simp_all [accepts, encode, eq_comm]

#print axioms accepts_iff
end RefTracker.CheckoutKey
