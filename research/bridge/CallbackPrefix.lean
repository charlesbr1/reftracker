import PendingReturns

namespace RefTracker.Bridge.CallbackPrefix
open CheckoutRights JavaReturns

inductive Event where
  | instruction (r : Row)
  | callback (call : Nat)
  deriving DecidableEq

def Event.bytecode : Event → List Row
  | .instruction r => [r] | .callback _ => []

def physical : List Event → List Row
  | [] => [] | e::es => e.bytecode ++ physical es

def count : List Event → Nat
  | [] => 0 | .instruction _::es => count es | .callback _::es => 1+count es

def weight (r : Row) := (elected r).length

def events (c : Call) := c.actions.map Event.instruction ++
  (if dispatches c.parent = 0 then [] else [.callback c.id])

private theorem take_prefix (rs : List Row) (tail : List Event) (n : Nat) :
    n ≤ rs.length → ((rs.map Event.instruction ++ tail).take n) = (rs.take n).map Event.instruction := by
  induction rs generalizing n with
  | nil =>
    intro le
    have eq : n = 0 := by simpa using le
    subst n; rfl
  | cons r rs ih =>
    cases n with
    | zero => intro; rfl
    | succ n => intro le; exact congrArg (Event.instruction r :: ·) (ih n (by simpa using le))

private theorem mapped (rs : List Row) : physical (rs.map Event.instruction) = rs ∧
    count (rs.map Event.instruction) = 0 := by
  induction rs <;> simp_all [physical,count,Event.bytecode]

theorem full (c : Call) : physical (events c) = c.actions ∧ count (events c) = dispatches c.parent := by
  have atMost : dispatches c.parent ≤ 1 := by
    have bound : ∀ p ∈ releasePaths, dispatches p ≤ 1 :=
      List.all_eq_true.mp (by decide : releasePaths.all (fun p => decide (dispatches p ≤ 1)) = true) |> fun h p hp => of_decide_eq_true (h p hp)
    exact bound _ c.outer
  have go (rs : List Row) (tail : List Event) :
      physical (rs.map Event.instruction ++ tail) = rs ++ physical tail ∧
      count (rs.map Event.instruction ++ tail) = count tail := by
    induction rs <;> simp_all [physical,count,Event.bytecode]
  unfold events
  rw [(go _ _).1,(go _ _).2]
  split <;> simp_all [count,physical,Event.bytecode] <;> omega

private theorem partial_call (c : Call) (n : Nat) :
    count ((events c).take n) ≤ total weight (physical ((events c).take n)) ∧
    ∃ j, physical ((events c).take n) = c.actions.take j := by
  by_cases le : n ≤ c.actions.length
  · have same := take_prefix c.actions (if dispatches c.parent = 0 then [] else [.callback c.id]) n le
    unfold events
    rw [same,(mapped _).1,(mapped _).2]
    exact ⟨Nat.zero_le _,n,rfl⟩
  · have fits : (events c).length ≤ n := by
      unfold events; split <;> simp <;> omega
    have all := List.take_length_le fits
    rw [all,(full c).1,(full c).2,(call_counts c).1]
    exact ⟨Nat.le_refl _,c.actions.length,(List.take_length c.actions).symm⟩

/-- All methods may pause independently, even between winning the election
    and reaching invokevirtual. The callback may itself throw or reenter. -/
inductive Running : List Event → Prop
  | nil : Running []
  | work {es} (r : Row) (ok : Work r.op) : Running es → Running (.instruction r::es)
  | invocation {es out} (c : Call) (n : Nat) (other : Running es)
      (order : Merge ((events c).take n) es out) : Running out

theorem memory_merge {xs ys zs : List Event} (order : Merge xs ys zs) :
    Merge (physical xs) (physical ys) (physical zs) ∧ count zs = count xs + count ys := by
  induction order with
  | nil => exact ⟨.nil,rfl⟩
  | left e _ ih =>
    cases e with
    | instruction r => exact ⟨.left r ih.1,ih.2⟩
    | callback => exact ⟨ih.1,by simp [count,ih.2,Nat.add_assoc]⟩
  | right e _ ih =>
    cases e with
    | instruction r => exact ⟨.right r ih.1,ih.2⟩
    | callback => exact ⟨ih.1,by simp [count,ih.2]; omega⟩

theorem pieces {es} (run : Running es) : PendingReturns.Pieces (physical es) := by
  induction run with
  | nil => exact .nil
  | work r ok _ ih => exact .work r ok ih
  | invocation c n _ order ih =>
    obtain ⟨j,len⟩ := (partial_call c n).2
    have part := (memory_merge order).1
    rw [len] at part
    exact .invocation c j ih part

theorem no_extra_callbacks {es} (run : Running es) : count es ≤ total weight (physical es) := by
  induction run with
  | nil => exact Nat.le_refl _
  | work r _ _ ih => exact Nat.le_trans ih (Nat.le_add_left _ (weight r))
  | invocation c n _ order ih =>
    obtain ⟨merged,num⟩ := memory_merge order
    rw [num,merged_total _ merged]
    exact Nat.add_le_add (partial_call c n).1 ih

#print axioms no_extra_callbacks
end RefTracker.Bridge.CallbackPrefix
