import PinProjection
import Lifted

namespace RefTracker.Bridge.Joint

private def pinEvents (p : Path) : List Bool :=
  p.filterMap fun e =>
    match e.2 with
    | .node (.atom "faa") (.node (.atom "PINS") (.node _ (.node (.atom d) (.atom "[]")))) =>
      some (d == "1")
    | _ => none

private theorem certified_pairs : probePaths.all (fun p =>
    pinEvents p == [] || pinEvents p == [true,false]) := by decide

private def consume (held : Bool) : List Bool → Option Bool
  | [] => some held
  | x::xs => if x = held then none else consume x xs

private theorem concat (a b : List Bool) (x) :
    consume x (a++b) = (consume x a).bind (fun v => consume v b) := by
  induction a generalizing x with
  | nil => rfl
  | cons h t ih => simp only [List.cons_append,consume]; split <;> simp [ih]

private theorem all_pairs (ps : List Path) (ok : ∀ p ∈ ps, p ∈ probePaths) :
    consume false (ps.bind pinEvents) = some false := by
  induction ps with
  | nil => rfl
  | cons p ps ih =>
    have hp := List.all_eq_true.mp certified_pairs p (ok p (.head _))
    have rest := ih (fun q h => ok q (.tail p h))
    change consume false (pinEvents p ++ ps.bind pinEvents) = _
    rw [concat]
    simp only [Bool.or_eq_true,beq_iff_eq] at hp
    rcases hp with eq | eq <;> rw [eq] <;> exact rest

private def own (op : PinOp) (id : Tid) : List Bool :=
  match op with
  | .enter i => if id = i then [true] else []
  | .leave i => if id = i then [false] else []
  | _ => []

def strand (ops : Nat → PinOp) (id : Tid) : Nat → List Bool
  | 0 => []
  | n+1 => strand ops id n ++ own (ops n) id

/-- Each finite projection on one thread and one cell ends at a prefix of its
    call sequence. A suspended call can be cut immediately after its pin. -/
def CallPrefixes (ops : Nat → PinOp) := ∀ id t, ∃ (ps : List Path) (tail : List Bool),
  (∀ p ∈ ps, p ∈ probePaths) ∧ strand ops id t ++ tail = ps.bind pinEvents

private theorem feasible {ops : Nat → PinOp} (calls : CallPrefixes ops) (i t) :
    consume false (strand ops i t) ≠ none := by
  obtain ⟨ps,tail,ok,eq⟩ := calls i t
  have h := all_pairs ps ok
  rw [←eq,concat] at h
  intro bad
  simp [bad] at h

private theorem eval_strand {ops : Nat → PinOp} (calls : CallPrefixes ops) (i : Tid) (t) :
    consume false (strand ops i t) = some ((book ops t).live i) := by
  induction t with
  | zero => rfl
  | succ n ih =>
    have good := feasible calls i (n+1)
    simp only [strand,concat,ih,Option.bind_some] at good ⊢
    cases k : ops n with
    | idle | mark => simp [own,book,k,advance,consume]
    | enter j | leave j =>
      by_cases eq : i=j
      all_goals try subst j
      all_goals cases old : (book ops n).live i <;>
        simp_all [own,book,k,advance,put,consume,Fin.ext_iff]

theorem bracketed_from_calls {ops : Nat → PinOp} (calls : CallPrefixes ops) : bracketed ops := by
  intro t
  cases k : ops t with
  | idle | mark => trivial
  | enter i | leave i =>
    have h := feasible calls i (t+1)
    rw [strand,concat,eval_strand calls i t,k] at h
    cases before : (book ops t).live i <;> simp_all [own,consume]

/-- Under normal call-prefix accounting the separate bracketedness hypothesis
    follows from the compiled paths of this implementation. -/
theorem empty_sample_from_calls {tr : Trace} (ok : Consistent tr) (c : Nat) (ops : Nat → PinOp)
    (initial : tr.initial (.pins c) = .word 0) (rows : ∀ t, PinRow tr c t (ops t))
    (calls : CallPrefixes ops) {t e} (sample : tr.event t = some e) (loc : e.loc = .pins c)
    (read : e.access = .read (.word 0)) :
    (book ops t).marked = false ∧ ∀ i : Tid, (book ops t).live i = false :=
  empty_sample ok c ops initial rows (bracketed_from_calls calls) sample loc read

end RefTracker.Bridge.Joint
