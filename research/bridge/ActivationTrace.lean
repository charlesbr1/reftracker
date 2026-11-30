import KeyOrigin

namespace RefTracker.Bridge.ActivationTrace
open Joint

/-- A finite execution observed in synchronization order, with local frame
    transitions inserted in each thread's program order. Leaving a frame also
    covers unwinding it on an exceptional exit. No event has a call or loan id. -/
inductive Step where
  | enter (method : String)
  | leave
  | memory (pc : Nat) (loc : Loc) (access : Access)
  | other

structure Raw where
  count : Nat
  initial : Loc → Value
  thread : Nat → Nat
  step : Nat → Step

structure Frame where
  method : String
  origin : Nat

private def helper (parent child : String) : Bool :=
  (parent == "acquire" && ["matches","admit","prepare"].contains child) ||
  (parent == "release" && child == "retire")

def stack (x : Raw) (thread : Nat) : Nat → List Frame
  | 0 => []
  | t+1 =>
    let prev := stack x thread t
    if x.thread t ≠ thread then prev else match x.step t with
    | .enter m =>
      let id := match prev with
        | f::_ => if helper f.method m then f.origin else t
        | [] => t
      ⟨m,id⟩ :: prev
    | .leave => prev.drop 1
    | _ => prev

private theorem previous_entry (x : Raw) (thread t : Nat) :
    ∀ f ∈ stack x thread t, f.origin < t ∧ x.thread f.origin = thread ∧
      ∃ m, x.step f.origin = .enter m := by
  induction t with
  | zero => simp [stack]
  | succ t ih =>
    have keep (f) (h : f ∈ stack x thread t) := (ih f h).imp_left Nat.lt.step
    intro f h
    by_cases same : x.thread t = thread
    · cases ev : x.step t with
      | enter m =>
        simp only [stack,same,ne_eq,not_true_eq_false,if_false,ev,List.mem_cons] at h
        rcases h with rfl | old
        · cases prev : stack x thread t with
          | nil => exact ⟨by simp [prev],by simpa [prev] using same, m,by simpa [prev] using ev⟩
          | cons p ps =>
            simp only [prev]
            split
            · exact keep p (by simp [prev])
            · exact ⟨by omega,same,m,ev⟩
        · exact keep f old
      | leave =>
        simp only [stack,same,ne_eq,not_true_eq_false,if_false,ev] at h
        apply keep
        cases prev : stack x thread t with
        | nil => simp [prev] at h
        | cons p ps => exact .tail p (by simpa [prev] using h)
      | memory | other => exact keep f (by simpa [stack,same,ev] using h)
    · exact keep f (by simpa [stack,same] using h)

def rawTrace (x : Raw) : Trace := ⟨x.initial,fun t => do
  let .memory pc l a := x.step t | none
  let f ← (stack x (x.thread t) t).head?
  return ⟨x.thread t,f.origin,pc,l,a⟩⟩

/-- Every memory action in a live frame gets a unique tag from its own
    thread's actual entry. Reentrant calls get distinct entry positions. -/
theorem memory_origin (x : Raw) {t pc l a} (m : x.step t = .memory pc l a)
    (live : stack x (x.thread t) t ≠ []) :
    ∃ id, (rawTrace x).event t = some ⟨x.thread t,id,pc,l,a⟩ ∧
      id < t ∧ x.thread id = x.thread t ∧ ∃ name, x.step id = .enter name := by
  cases frames : stack x (x.thread t) t with
  | nil => exact (live frames).elim
  | cons f fs => exact ⟨f.origin,by simp [rawTrace,m,frames],
      previous_entry x _ t f (by simp [frames])⟩

def execution (x : Raw) : JMM.Execution := {
  count := x.count
  before := fun i j => decide (i < j)
  program := fun i j => x.thread i = x.thread j ∧ i < j
  initial := x.initial
  action := (rawTrace x).event
  source := fun t => ((rawTrace x).event t).bind fun e =>
    KeyOrigin.lastWrite ((rawTrace x).log e.loc) t }

/-- In synchronization order the JDK requires each atomic read to return the
    immediately preceding value, and a strong CAS to report equality. -/
structure Operands (x : Raw) : Prop where
  live : ∀ t pc l a, t < x.count → x.step t = .memory pc l a → stack x (x.thread t) t ≠ []
  read : ∀ t pc l a v, t < x.count → x.step t = .memory pc l a → a.old = some v →
    v = (rawTrace x).atTime t l
  cas : ∀ t pc l v a b won, t < x.count → x.step t = .memory pc l (.cas v a b won) →
    (won = true ↔ v = a)

private theorem from_memory {x : Raw} {t e} (ev : (rawTrace x).event t = some e) :
    x.step t = .memory e.pc e.loc e.access := by
  cases h : x.step t <;> simp [rawTrace,h] at ev
  rename_i pc l a
  obtain ⟨f,_,rfl⟩ := ev
  rfl

theorem legal (x : Raw) (ok : Operands x) : JMM.Legal (execution x) := by
  constructor
  · exact fun _ _ _ _ p => decide_eq_true p.2
  · simp [execution]
  · exact fun _ _ _ _ _ _ a b => decide_eq_true (Nat.lt_trans (of_decide_eq_true a) (of_decide_eq_true b))
  · intro i j _ _ diff; simp [execution]; omega
  · intro i e v bound ev old
    change (rawTrace x).event i = some e at ev
    have value := ok.read _ _ _ _ _ bound (from_memory ev) old
    have history := KeyOrigin.lastWrite_spec ((rawTrace x).log e.loc) i
    simp only [execution,ev,Option.bind]
    cases h : KeyOrigin.lastWrite ((rawTrace x).log e.loc) i with
    | none =>
      rw [h] at history
      exact ⟨value.trans history.1,fun k _ before => history.2 k (of_decide_eq_true before)⟩
    | some j =>
      rw [h] at history
      exact ⟨Nat.lt_trans history.1 bound,decide_eq_true history.1,value ▸ history.2.1,
        fun k _ lo hi => history.2.2 k (of_decide_eq_true lo) (of_decide_eq_true hi)⟩
  · intro i e v a b won bound ev step
    exact ok.cas i e.pc e.loc v a b won bound (step ▸ from_memory ev)

/-- Build the shared synchronization execution and the invocation at each
    instruction from one trace. No supplied read-from map or call ids. -/
theorem reconstruct (x : Raw) (ok : Operands x) :
    JMM.Legal (execution x) ∧ ∀ t pc l a, t < x.count → x.step t = .memory pc l a →
      ∃ id, (JMM.trace (execution x)).event (JMM.rank (execution x) t) =
          some ⟨x.thread t,id,pc,l,a⟩ ∧
        id < t ∧ x.thread id = x.thread t ∧ ∃ name, x.step id = .enter name := by
  refine ⟨legal x ok,?_⟩
  intro t pc l a bound step
  rw [JMM.action_at (legal x ok) bound]
  exact memory_origin x step (ok.live _ _ _ _ bound step)

#print axioms reconstruct

/-- Number the finite per-thread instruction lists consecutively. Only indices
    on the same thread represent program order. A synchronization instruction
    carries its rank in the JLS synchronization order. -/
structure Threads extends Raw where
  sync : Nat → Option Nat
  ordered : ∀ i j a b, i < j → j < count → thread i = thread j →
    sync i = some a → sync j = some b → a < b

private def anchor (p : Threads) (thread : Nat) : Nat → Nat
  | 0 => 0
  | n+1 => max (anchor p thread n)
    (if p.thread n = thread then (p.sync n).elim 0 Nat.succ else 0)

private theorem monotone (p : Threads) (thread : Nat) {i j} (le : i ≤ j) :
    anchor p thread i ≤ anchor p thread j := by
  induction j with
  | zero => have := Nat.eq_zero_of_le_zero le; subst i; exact Nat.le_refl _
  | succ j ih =>
    by_cases eq : i = j+1
    · rw [eq]; exact Nat.le_refl _
    · exact Nat.le_trans (ih (by omega)) (Nat.le_max_left _ _)

private theorem sync_anchor (p : Threads) {i a} (bi : i < p.count) (atI : p.sync i = some a) :
    anchor p (p.thread i) (i+1) = a+1 := by
  have bound (j) (le : j ≤ i) : anchor p (p.thread i) j ≤ a+1 := by
    induction j with
    | zero => exact Nat.zero_le _
    | succ j ih =>
      apply Nat.max_le.mpr ⟨ih (by omega),?_⟩
      by_cases eq : p.thread j = p.thread i
      · simp only [if_pos eq]
        cases h : p.sync j with
        | none => exact Nat.zero_le _
        | some b => exact Nat.succ_le_succ (Nat.le_of_lt (p.ordered j i b a (by omega) bi eq h atI))
      · simp [eq]
  simp [anchor,atI,Nat.max_eq_right (bound i (Nat.le_refl _))]

def stamp (p : Threads) (i : Nat) := anchor p (p.thread i) (i+1) * (p.count+1) + i

private theorem separate {a b i j n : Nat} (lt : a < b) (bi : i < n) :
    a*n+i < b*n+j := by
  have le := Nat.mul_le_mul_right n (show a+1 ≤ b by omega)
  rw [Nat.add_mul,Nat.one_mul] at le; omega

theorem program_order (p : Threads) {i j} (lt : i < j) (bj : j < p.count)
    (same : p.thread i = p.thread j) : stamp p i < stamp p j := by
  have order := monotone p (p.thread j) (show i+1 ≤ j+1 by omega)
  unfold stamp; rw [same]
  cases Nat.eq_or_lt_of_le order with
  | inl eq => rw [eq]; omega
  | inr more => exact separate more (by omega)

theorem synchronization_order (p : Threads) {i j a b} (bi : i < p.count) (bj : j < p.count)
    (si : p.sync i = some a) (sj : p.sync j = some b) (lt : a < b) : stamp p i < stamp p j := by
  unfold stamp
  rw [sync_anchor p bi si,sync_anchor p bj sj]
  exact separate (by omega) (by omega)

/-- Decode the original index from its stamp. There is no tie even for
    unrelated instructions between the same two synchronization actions. -/
theorem decode_stamp (p : Threads) {i} (bi : i < p.count) :
    stamp p i % (p.count+1) = i := by
  simp [stamp,Nat.add_mod,Nat.mod_eq_of_lt (show i < p.count+1 by omega)]

private def endOf (p : Threads) : Nat → Nat
  | 0 => 0
  | i+1 => max (endOf p i) (stamp p i + 1)

private theorem within (p : Threads) {i n} (h : i < n) : stamp p i < endOf p n := by
  induction n with
  | zero => omega
  | succ n ih =>
    by_cases eq : i = n
    · subst n; exact Nat.lt_of_lt_of_le (Nat.lt_succ_self _) (Nat.le_max_right _ _)
    · exact Nat.lt_of_lt_of_le (ih (by omega)) (Nat.le_max_left _ _)

def weave (p : Threads) : Raw :=
  let index := fun t => t % (p.count+1)
  { count := endOf p p.count, initial := p.initial, thread := fun t => p.thread (index t),
    step := fun t => if index t < p.count ∧ stamp p (index t) = t then p.step (index t) else .other }

theorem at_stamp (p : Threads) {i} (bi : i < p.count) :
    (weave p).step (stamp p i) = p.step i ∧
    (weave p).thread (stamp p i) = p.thread i := by simp [weave,decode_stamp p bi,bi]

/-- Every physical instruction in the finite input occurs in the joint heap
    with an invocation tag recovered from that thread. The synchronization
    projection preserves both ordering relations proven above. -/
theorem from_threads (p : Threads) (ok : Operands (weave p)) {i pc l a}
    (bound : i < p.count) (atI : p.step i = .memory pc l a) :
    ∃ id, (JMM.trace (execution (weave p))).event (JMM.rank (execution (weave p)) (stamp p i)) =
        some ⟨p.thread i,id,pc,l,a⟩ ∧ id < stamp p i ∧
      (weave p).thread id = p.thread i ∧ ∃ name, (weave p).step id = .enter name := by
  obtain ⟨step,tid⟩ := at_stamp p bound
  have observed := (reconstruct _ ok).2 (stamp p i) pc l a (within p bound) (step.trans atI)
  rwa [tid] at observed

#print axioms from_threads
#print axioms synchronization_order
end RefTracker.Bridge.ActivationTrace
