import Lean

namespace PhysicalPins

/-- Java long's *bit pattern*; the sign is irrelevant to getAndAdd and != 0. -/
abbrev Word := BitVec 64
abbrev H : Nat := 9223372036854775808
def base (marked : Bool) := if marked then H else 0
def pack (marked : Bool) (pins : Nat) : Word := BitVec.ofNat 64 (base marked + pins)
def mask : Word := BitVec.ofNat 64 H

theorem decoded {n : Nat} (m : Bool) (bound : n < H) :
    (pack m n).toNat = base m + n := by
  cases m <;> simp [pack, base, H] at * <;> omega

theorem pin {p n : Nat} (m : Bool) (domain : p < H) (oneAvailable : n < p) :
    (pack m n + 1 : Word).toNat = base m + (n+1) := by
  rw [BitVec.toNat_add, decoded m (by omega)]
  have one : (1 : Word).toNat = 1 := rfl
  rw [one]
  have h : base m + n + 1 < 2^64 := by
    cases m <;> simp [base,H] at * <;> omega
  rw [Nat.mod_eq_of_lt h]
  omega

theorem unpin {p n : Nat} (m : Bool) (domain : p < H) (inside : n ≤ p) (present : 0 < n) :
    (pack m n - 1 : Word).toNat = base m + (n-1) := by
  rw [BitVec.toNat_sub, decoded m (by omega)]
  have one : (1 : Word).toNat = 1 := rfl
  rw [one]
  have h : base m + (n-1) < 2^64 := by
    cases m <;> simp [base,H] at * <;> omega
  have hs : (base m + n) + (2^64 - 1) = 2^64 + (base m + (n-1)) := by omega
  rw [hs, Nat.add_mod_left, Nat.mod_eq_of_lt h]

theorem zero_test {n : Nat} (m : Bool) (bound : n < H) :
    ((pack m n).toNat = 0) ↔ (m = false ∧ n = 0) := by
  rw [decoded m bound]
  cases m <;> simp [base, H] <;> omega

theorem mark {n : Nat} (m : Bool) (bound : n < H) :
    (pack m n ||| mask) = pack true n := by
  apply BitVec.eq_of_toNat_eq
  rw [BitVec.toNat_or, decoded m bound, decoded true bound]
  have hm : mask.toNat = H := by decide
  rw [hm]
  have split : H + n = H ||| n := by
    simpa using (Nat.mul_add_lt_is_or (i:=63) (b:=n) bound 1)
  cases m <;> simp only [base, Bool.false_eq_true, ↓reduceIte, Nat.zero_add] <;>
    rw [split] <;> apply Nat.eq_of_testBit_eq <;> intro j <;> simp only [Nat.testBit_or] <;>
    cases H.testBit j <;> cases n.testBit j <;> rfl

/-- The Java expression previousPins & Long.MAX_VALUE decodes even the
negative marked raw word into its exact nonnegative low count. -/
def lower : Word := BitVec.ofNat 64 (2^63 - 1)

theorem low_count {n : Nat} (marked : Bool) (bound : n < H) :
    ((pack marked n) &&& lower).toNat = n := by
  have m : lower.toNat = 2^63 - 1 := by decide
  rw [BitVec.toNat_and, m, decoded marked bound, Nat.and_pow_two_is_mod]
  change n < 2^63 at bound
  cases marked <;> simp [base,H,Nat.mod_eq_of_lt bound, Nat.add_mod_left]

theorem increment (m : Bool) (n : Nat) (cap : n+1 < PhysicalPins.H) :
    PhysicalPins.pack m n + 1 = PhysicalPins.pack m (n+1) := by
  apply BitVec.eq_of_toNat_eq
  rw [PhysicalPins.pin m (p:=n+1) cap (by omega), PhysicalPins.decoded m cap]

theorem decrement (m : Bool) (n : Nat) (cap : n < PhysicalPins.H) (pos : 0 < n) :
    PhysicalPins.pack m n - 1 = PhysicalPins.pack m (n-1) := by
  apply BitVec.eq_of_toNat_eq
  rw [PhysicalPins.unpin m (p:=n) cap (by omega) pos, PhysicalPins.decoded m (by omega)]

#print axioms low_count
#print axioms pin
#print axioms unpin
#print axioms mark
#print axioms zero_test
end PhysicalPins
