import JointHistory

namespace RefTracker.Bridge.JMM

open Joint

/-- A finite prefix of synchronization actions. Indices name actions; their
    numerical order has no semantic significance. Other locations and non-tracker
    actions may occupy positions. Atomic VarHandle operations are indivisible. -/
structure Execution where
  count : Nat
  before : Nat → Nat → Bool
  program : Nat → Nat → Prop
  initial : Loc → Value
  action : Nat → Option Event
  source : Nat → Option Nat

def Execution.write (x : Execution) (i : Nat) (l : Loc) : Option Value := do
  let e ← x.action i
  if e.loc = l then e.access.written else none

/-- JLS 17.4.4 and 17.4.7 restricted to the finite prefix. Source none denotes
    initialization. The read portion of an RMW precedes its own write. -/
structure Legal (x : Execution) : Prop where
  programOrder : ∀ i j, i < x.count → j < x.count → x.program i j → x.before i j
  irrefl : ∀ i, i < x.count → x.before i i = false
  trans : ∀ i j k, i < x.count → j < x.count → k < x.count →
    x.before i j → x.before j k → x.before i k
  total : ∀ i j, i < x.count → j < x.count → i ≠ j → x.before i j ∨ x.before j i
  reads : ∀ i e v, i < x.count → x.action i = some e → e.access.old = some v →
    match x.source i with
    | none => v = x.initial e.loc ∧ ∀ k, k < x.count → x.before k i → x.write k e.loc = none
    | some j => j < x.count ∧ x.before j i ∧ x.write j e.loc = some v ∧
        ∀ k, k < x.count → x.before j k → x.before k i → x.write k e.loc = none
  cas : ∀ i e v a b won, i < x.count → x.action i = some e →
    e.access = .cas v a b won → (won = true ↔ v = a)

private def tally (p : Nat → Bool) : Nat → Nat
  | 0 => 0
  | n+1 => tally p n + (if p n then 1 else 0)

private theorem monotone {p q : Nat → Bool} (n)
    (sub : ∀ i, i < n → p i → q i) : tally p n ≤ tally q n := by
  induction n with
  | zero => exact Nat.le_refl _
  | succ n ih =>
    have prev := ih (fun i h => sub i (by omega))
    have _head := sub n (Nat.lt_succ_self n)
    cases hp : p n <;> cases hq : q n <;> simp_all [tally] <;> omega

private theorem strict {p q : Nat → Bool} (n j) (atJ : j < n)
    (sub : ∀ i, i < n → p i → q i) (off : p j = false) (on : q j = true) :
    tally p n < tally q n := by
  induction n with
  | zero => omega
  | succ n ih =>
    have smaller : ∀ i, i < n → p i → q i := fun i h => sub i (by omega)
    by_cases eq : j = n
    · subst j
      have prev := monotone (p:=p) (q:=q) n smaller
      simp [tally,off,on]; omega
    · have prev := ih (by omega) smaller
      have _head := sub n (Nat.lt_succ_self n)
      cases hp : p n <;> cases hq : q n <;> simp_all [tally] <;> omega

def rank (x : Execution) (i : Nat) := tally (fun k => x.before k i) x.count

theorem rank_order {x : Execution} (ok : Legal x) {i j} (bi : i < x.count) (bj : j < x.count) :
    rank x i < rank x j ↔ x.before i j := by
  have forward (a b) (ba : a < x.count) (bb : b < x.count) (ab : x.before a b) :
      rank x a < rank x b :=
    strict x.count a ba (fun k bk ka => ok.trans k a b bk ba bb ka ab) (ok.irrefl a ba) ab
  refine ⟨fun h => ?_,forward i j bi bj⟩
  by_cases eq : i = j
  · subst j; omega
  rcases ok.total i j bi bj eq with yes | no
  · exact yes
  · have := forward j i bj bi no; omega

private theorem rank_inj {x : Execution} (ok : Legal x) {i j} (bi : i < x.count) (bj : j < x.count)
    (eq : rank x i = rank x j) : i = j := by
  by_cases same : i = j
  · exact same
  have different := same
  rcases ok.total i j bi bj different with h | h
  · have := (rank_order ok bi bj).mpr h; omega
  · have := (rank_order ok bj bi).mpr h; omega

open Classical in
private noncomputable def selectId (x : Execution) (t : Nat) : Option Nat := by
  exact if h : ∃ i, i < x.count ∧ rank x i = t then some (Classical.choose h) else none

private theorem selected {x t i} (h : selectId x t = some i) : i < x.count ∧ rank x i = t := by
  unfold selectId at h
  split at h
  · rename_i ex
    cases Option.some.inj h
    exact Classical.choose_spec ex
  · contradiction

private theorem at_rank {x} (ok : Legal x) {i} (b : i < x.count) :
    selectId x (rank x i) = some i := by
  unfold selectId
  split
  · rename_i ex
    obtain ⟨fits,eq⟩ := Classical.choose_spec ex
    exact congrArg some (rank_inj ok fits b eq)
  · rename_i no; exact (no ⟨i,b,rfl⟩).elim

noncomputable def trace (x : Execution) : Trace :=
  ⟨x.initial,fun t => (selectId x t).bind x.action⟩

theorem action_at {x} (ok : Legal x) {i} (b : i < x.count) :
    (trace x).event (rank x i) = x.action i := by simp [trace,at_rank ok b]

private theorem event_id {x t e} (ev : (trace x).event t = some e) :
    ∃ i, i < x.count ∧ rank x i = t ∧ x.action i = some e := by
  cases h : selectId x t with
  | none => simp [trace,h] at ev
  | some i => exact ⟨i,(selected h).1,(selected h).2,by simpa [trace,h] using ev⟩

private theorem written_at {x} (ok : Legal x) {i} (b : i < x.count) (l) :
    ((trace x).log l).write (rank x i) = x.write i l := by
  simp [Trace.log,action_at ok b,Execution.write]

private theorem gap {x : Execution} (ok : Legal x) (l : Loc) (t : Nat)
    (absent : ∀ k, k < x.count → rank x k = t → x.write k l = none) :
    ((trace x).log l).write t = none := by
  cases choice : selectId x t with
  | none => simp [trace,Trace.log,choice]
  | some k =>
    obtain ⟨b,eq⟩ := selected choice
    rw [←eq,written_at ok b]
    exact absent k b eq

theorem consistent {x} (ok : Legal x) : Consistent (trace x) := by
  constructor
  · intro t e v evt read
    obtain ⟨i,bi,rfl,act⟩ := event_id evt
    have sees := ok.reads i e v bi act read
    cases source : x.source i with
    | none =>
      rw [source] at sees
      obtain ⟨rfl,last⟩ := sees
      apply Volatile.Reads.initial
      intro t lt
      exact gap ok _ _ fun k bk eq => last k bk ((rank_order ok bk bi).mp (by omega))
    | some j =>
      rw [source] at sees
      obtain ⟨bj,earlier,w,last⟩ := sees
      apply Volatile.Reads.written (rank x j) v ((rank_order ok bj bi).mpr earlier)
        ((written_at ok bj _).trans w)
      intro t lo hi
      exact gap ok _ _ fun k bk eq => last k bk ((rank_order ok bj bk).mp (eq ▸ lo))
        ((rank_order ok bk bi).mp (by omega))
  · intro t e v a b won evt cas
    obtain ⟨i,bi,_,act⟩ := event_id evt
    exact ok.cas i e v a b won bi act cas

/-- All fields of all cells and items have a single joint heap at each prefix.
    No per-field history, clock assignment or joint heap is an input. -/
theorem physical_histories {x} (ok : Legal x) :
    ∃ tr : Trace, Consistent tr ∧ (∀ i, i < x.count → tr.event (rank x i) = x.action i) ∧
      ∀ heap : Nat → Loc → Value, heap 0 = x.initial →
        (∀ t l, heap (t+1) l = ((tr.log l).write t).getD (heap t l)) → heap = tr.atTime :=
  ⟨trace x,consistent ok,fun _ bi => action_at ok bi,fun heap init step => unique_heap _ heap init step⟩

/-- Extend an execution by one later synchronization action. Action names are
    stable; they can be assigned in any order in the initial finite prefix. -/
structure Append (x y : Execution) : Prop where
  size : y.count = x.count+1
  initial : y.initial = x.initial
  kept : ∀ i, i < x.count → y.action i = x.action i
  order : ∀ i j, i < x.count → j < x.count → y.before i j = x.before i j
  last : ∀ i, i < x.count → y.before i x.count

private theorem tally_congr {p q : Nat → Bool} (n) (agree : ∀ i, i < n → p i = q i) :
    tally p n = tally q n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [tally,ih (fun i hi => agree i (by omega)),agree n (by omega)]

private theorem tally_full {p : Nat → Bool} (n) (allOn : ∀ i, i < n → p i) : tally p n = n := by
  induction n with
  | zero => rfl
  | succ n ih => simp [tally,ih (fun i hi => allOn i (by omega)),allOn n (by omega)]

private theorem kept_rank {x y} (hy : Legal y) (ext : Append x y) {i} (hi : i < x.count) :
    rank y i = rank x i := by
  have sy := ext.size
  have hn : y.before x.count i = false := by
    cases h : y.before x.count i with
    | false => rfl
    | true =>
      have cycle := hy.trans i x.count i (by omega) (by omega) (by omega) (ext.last _ hi) h
      simp [hy.irrefl i (by omega)] at cycle
  simp [rank,sy,tally,hn,tally_congr x.count (fun j hj => ext.order j i hj hi)]

private theorem last_rank {x y} (hy : Legal y) (ext : Append x y) : rank y x.count = x.count := by
  have sy := ext.size
  simp [rank,sy,tally,tally_full x.count ext.last,hy.irrefl x.count (by omega)]

private theorem kept_events {x y} (hx : Legal x) (hy : Legal y) (ext : Append x y)
    {t} (within : t < x.count) : (trace y).event t = (trace x).event t := by
  cases ey : (trace y).event t with
  | some e =>
    obtain ⟨i,bi,rk,act⟩ := event_id ey
    have sy := ext.size
    have old : i < x.count := by
      by_cases good : i < x.count
      · exact good
      · have eq : i = x.count := by omega
        rw [eq,last_rank hy ext] at rk
        omega
    rw [kept_rank hy ext old] at rk
    rw [←rk,action_at hx old,←ext.kept i old,act]
  | none =>
    cases ex : (trace x).event t with
    | none => rfl
    | some e =>
      obtain ⟨i,bi,rk,act⟩ := event_id ex
      rw [←rk,←kept_rank hy ext bi,action_at hy (by have := ext.size; omega),ext.kept i bi,act] at ey
      contradiction

theorem prefix_heap {x y} (hx : Legal x) (hy : Legal y) (ext : Append x y) (t)
    (within : t ≤ x.count) (l : Loc) : (trace y).atTime t l = (trace x).atTime t l := by
  induction t with
  | zero => exact congrFun ext.initial l
  | succ n ih =>
    have w : ((trace y).log l).write n = ((trace x).log l).write n := by
      simp only [Trace.log,kept_events hx hy ext (show n < x.count by omega)]
    change (((trace y).log l).write n).getD ((trace y).atTime n l) = (((trace x).log l).write n).getD ((trace x).atTime n l)
    rw [w,ih (by omega)]

/-- In an execution given by an unbounded chain of finite synchronization
    prefixes, no continuation changes the reconstructed heap of any old prefix. -/
theorem continuation_heap (xs : Nat → Execution) (ok : ∀ n, Legal (xs n))
    (ext : ∀ n, Append (xs n) (xs (n+1))) (n k t : Nat) (within : t ≤ (xs n).count) (l) :
    (trace (xs (n+k))).atTime t l = (trace (xs n)).atTime t l := by
  have size (j) : (xs (n+j)).count = (xs n).count+j := by
    induction j with
    | zero => rfl
    | succ j ih => rw [←Nat.add_assoc n j 1,(ext (n+j)).size,ih]; omega
  induction k with
  | zero => rfl
  | succ k ih =>
    exact (prefix_heap (ok _) (ok _) (ext (n+k)) t (by rw [size]; omega) l).trans ih

#print axioms continuation_heap
#print axioms physical_histories
end RefTracker.Bridge.JMM
