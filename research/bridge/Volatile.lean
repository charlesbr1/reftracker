import Reutilisation
import CheckoutKey

namespace RefTracker.Bridge.Volatile

/-- A synchronization-order-consistent read of one Java volatile field. The chosen write
    precedes the read, with no intervening write to that field (JLS 17.4.7). -/
inductive Reads (l : Reuse.Log α) (r : Nat) : α → Prop where
  | initial (noneBefore : ∀ t, t < r → l.write t = none) : Reads l r l.initial
  | written (w : Nat) (v : α) (earlier : w < r) (source : l.write w = some v)
      (last : ∀ t, w < t → t < r → l.write t = none) : Reads l r v

theorem observation {l : Reuse.Log α} {r v} (read : Reads l r v) : Reuse.before l r = v := by
  cases read with
  | initial untouched =>
    apply Reuse.stable l (· = l.initial) (a:=0) (Nat.zero_le r) rfl
    intro t val _ lt w
    simp [untouched t lt] at w
  | written w v earlier source last =>
    apply Reuse.stable l (· = v) (a:=w+1) earlier (by simp [Reuse.before,source])
    intro t val lo hi wr
    simp [last t lo hi] at wr

def mapLog (f : α → β) (l : Reuse.Log α) : Reuse.Log β :=
  ⟨f l.initial, fun t => (l.write t).map f⟩

theorem map_before (f : α → β) (l : Reuse.Log α) (t : Nat) :
    Reuse.before (mapLog f l) t = f (Reuse.before l t) := by
  induction t with
  | zero => rfl
  | succ n ih => cases w : l.write n <;> simp [Reuse.before, mapLog,w,ih] <;> exact ih

/-- Physical values of the single field selected by a query. Other fields may
    change independently. No atomic snapshot of the three fields is assumed. -/
inductive Stored where
  | text (v : Option String)
  | number (v : BitVec 64)
  | zero (v : Bool)

def fields : Stored → CheckoutKey.Fields
  | .text v => ⟨v,0,false⟩
  | .number v => ⟨none,v,false⟩
  | .zero v => ⟨none,0,v⟩

def clearedValue : CheckoutKey.Key → Stored
  | .text _ => .text none
  | .number n => if n = 0 then .zero false else .number 0

end RefTracker.Bridge.Volatile
