import JavaReturns

namespace RefTracker.Bridge.PendingReturns
open CheckoutRights JavaReturns

private def occurs (id : Nat) : List Nat → Nat
  | [] => 0
  | h::t => (if id = h then 1 else 0) + occurs id t

private theorem positive {id : Nat} (xs : List Nat) : 0 < occurs id xs ↔ id ∈ xs := by
  induction xs with
  | nil => simp [occurs]
  | cons h t ih => by_cases eq : id = h <;> simp [occurs,eq,ih,List.mem_cons] <;> omega

private theorem erased (id : Nat) {who : Nat} {xs : List Nat} (mem : who ∈ xs) :
    occurs id (xs.erase who) + (if who = id then 1 else 0) = occurs id xs := by
  induction xs with
  | nil => simp at mem
  | cons a xs ih =>
    by_cases eq : a = who
    · subst a; by_cases same : who = id <;> simp [same,Ne.symm,occurs,List.erase,Nat.add_comm]
    · have later : who ∈ xs := by simpa [List.mem_cons, Ne.symm eq] using mem
      have h := ih later
      simp only [List.erase, show (a == who) = false by simp [eq],Bool.false_eq_true,if_false,occurs]
      omega

private def issue (id : Nat) (r : Row) : Nat := match r.op with
  | .subtract _ call => if r.before = 2 ∧ call = id then 1 else 0
  | _ => 0

private def attempt (id : Nat) (r : Row) : Nat := match r.op with
  | .zeroCAS call => if call = id then 1 else 0
  | _ => 0

private def funded (b : Book) (rs : List Row) :=
  ∀ id n, total (attempt id) (rs.take n) ≤ occurs id b.pending + total (issue id) (rs.take n)

theorem merge_take {α : Type} {xs ys zs : List α} (m : Merge xs ys zs) (n : Nat) :
    ∃ i j, Merge (xs.take i) (ys.take j) (zs.take n) := by
  induction m generalizing n with
  | nil => exact ⟨0,0,by cases n <;> exact .nil⟩
  | left x _ ih =>
    cases n with
    | zero => exact ⟨0,0,.nil⟩
    | succ n => obtain ⟨i,j,rest⟩ := ih n; exact ⟨i+1,j,.left x rest⟩
  | right y _ ih =>
    cases n with
    | zero => exact ⟨0,0,.nil⟩
    | succ n => obtain ⟨i,j,rest⟩ := ih n; exact ⟨i,j+1,.right y rest⟩

theorem call_prefix (c : Call) (id n) :
    total (attempt id) (c.actions.take n) ≤ total (issue id) (c.actions.take n) := by
  have ok := c.branches
  unfold Call.actions
  cases f : form c.child <;> rw [f] at ok
  all_goals simp only [obeys] at ok
  all_goals cases n <;> try (exact Nat.le_refl 0)
  all_goals rename_i n; cases n <;> try (exact Nat.le_refl 0)
  all_goals rename_i n; cases n <;> simp_all [rows,total,attempt,issue]

inductive Pieces : List Row → Prop
  | nil : Pieces []
  | work {rs} (r : Row) (ok : Work r.op) : Pieces rs → Pieces (r::rs)
  | invocation {rs out} (c : Call) (n : Nat) (other : Pieces rs)
      (order : Merge (c.actions.take n) rs out) : Pieces out

theorem complete_pieces {rs n} (all : Calls rs n) : Pieces rs := by
  induction all with
  | nil => exact .nil
  | work r ok _ ih => exact .work r ok ih
  | invocation c _ order ih => exact .invocation c c.actions.length ih (by simpa using order)

private theorem take_twice {α} (xs : List α) (i n : Nat) :
    (xs.take n).take i = xs.take (min i n) := by
  induction xs generalizing i n with
  | nil => simp
  | cons x xs ih =>
    cases i <;> cases n <;> simp [List.take,Nat.succ_min_succ,ih]

private theorem funds {rs} (all : Pieces rs) (root) : funded (initial root) rs := by
  intro id len
  induction all generalizing len with
  | nil => simp [total,initial,occurs]
  | work r allowed _ ih =>
    obtain ⟨op,w⟩ := r
    cases len with
    | zero => exact Nat.zero_le _
    | succ l => cases allowed <;> simpa [total,attempt,issue] using ih l
  | invocation c n _ order ih =>
    obtain ⟨i,j,part⟩ := merge_take order len
    have one := call_prefix c id (min i n)
    have others := ih j
    rw [merged_total _ part,merged_total _ part]
    simp only [take_twice] at *
    omega

/-- The API client accounts only for its ownership and admission boundaries.
    The fallback CAS consumes a permission supplied by its own compiled branch. -/
def localRule (k : Bool) (b : Book) (r : Row) : Prop :=
  match r.op with | .zeroCAS _ => True | _ => permits k b r.before r.op

private theorem allow {k b r rs} (localOk : localRule k b r) (credit : funded b (r::rs)) :
    permits k b r.before r.op := by
  obtain ⟨a,w⟩ := r
  cases a <;> try exact localOk
  rename_i who
  have h := credit who 1
  simp [total,attempt,issue] at h
  exact (positive b.pending).mp (by omega)

private theorem carry {k b r rs} (ok : permits k b r.before r.op) (f : funded b (r::rs)) :
    funded (advance r.before b r.op) rs := by
  intro id n
  have h := f id (n+1)
  obtain ⟨a,w⟩ := r
  have balance : occurs id (advance w b a).pending + attempt id ⟨a,w⟩ = occurs id b.pending + issue id ⟨a,w⟩ := by
    cases a <;> simp [advance,attempt,issue]
    all_goals first
      | (rename_i call; simpa [eq_comm] using erased id (who:=call) ok)
      | (split <;> simp_all [occurs,eq_comm] <;> omega)
  change total (attempt id) (rs.take n) ≤ occurs id (advance w b a).pending + total (issue id) (rs.take n)
  simp only [List.take,total] at h
  omega

def Client (k : Bool) (b : Book) : List Row → Prop
  | [] => True
  | r::rs => localRule k b r ∧ Client k (advance r.before b r.op) rs

def LegalRows (k : Bool) (b : Book) : List Row → Prop
  | [] => True
  | r::rs => permits k b r.before r.op ∧ LegalRows k (advance r.before b r.op) rs

private theorem build {k} (rs : List Row) (b : Book) (client : Client k b rs) (ok : funded b rs) :
    LegalRows k b rs := by
  induction rs generalizing b with
  | nil => trivial
  | cons r rs ih =>
    have step := allow client.1 ok
    exact ⟨step,ih _ client.2 (carry step ok)⟩

theorem actual_fallbacks {k root rs} (cs : Pieces rs) (client : Client k (initial root) rs) :
    LegalRows k (initial root) rs := build rs _ client (funds cs root)

end RefTracker.Bridge.PendingReturns
