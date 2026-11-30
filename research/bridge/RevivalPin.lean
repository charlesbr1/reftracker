import Refinement
import RearmReturns

namespace RefTracker.Bridge.RevivalPin
open Joint

private def args (s : String) (xs : List String) := Term.app s (xs.map Term.atom)
private def zeroCredit (p : Path) := p.contains (170,Term.app "ifne no" [args "lcmp" ["@161","0"]])
private def pin (n : String) := args "faa" ["PINS","@1",n]

/-- A normal probe that revives raw zero sets the permanent mark before its
    decrement. The handler for an exceptional interruption is verified separately. -/
theorem normal_revival : probePaths.all (fun p => !zeroCredit p ||
    (p.contains (38,pin "1") && p.contains (161,args "faa" ["RIGHTS","@1","2"]) &&
     p.contains (181,args "or" ["PINS","@1","-9223372036854775808"]) && p.contains (208,pin "-1"))) := by decide

private theorem keeps_mark (s : Budget.State) (k : Budget.Kind) (m : s.pins.marked = true) :
    (Budget.advance k s).pins.marked = true := by cases k <;> first | rfl | exact m

private theorem mark_sticks {a b t n} (h : Budget.History a b) (set : h.kind n = .seal) (later : n < t) :
    (h.state t).pins.marked = true := by
  induction t with
  | zero => omega
  | succ t ih =>
    rw [h.steps]
    by_cases same : t = n
    · rw [same,set]; rfl
    · exact keeps_mark _ _ (ih (by omega))

private theorem seal_kind {tr : Trace} {c t k} (r : Budget.Row tr (.pins c) t (Budget.pinOp k))
    {e old} (act : tr.event t = some e) (loc : e.loc = .pins c)
    (op : e.access = .bitOr old PhysicalPins.mask) : k = .seal := by
  cases k <;> try rfl
  all_goals first
    | (change (tr.log (.pins c)).write t = none at r; simp [Trace.log,act,loc,op,Access.written] at r)
    | (obtain ⟨_,_,ev,_,other⟩ := r; rw [act] at ev; cases Option.some.inj ev; rw [op] at other; contradiction)

/-- Local bindings for the zero-result branch of this dynamic probe. Timestamps
    come from the same synchronization order as the retirement's pin sample. -/
structure Normal (x : JMM.Execution) (c : Nat) where
  site : Sites x
  cell : site.cell = c
  path : Path
  inner : path ∈ probePaths
  branch : zeroCredit path
  ordered : ∀ pc next, (pc = 38 ∧ next = 161 ∨ pc = 161 ∧ next = 181 ∨ pc = 181 ∧ next = 208) →
    x.program (site.index pc) (site.index next)
  enter : ProbeCalls.stream x c (site.tick 38) = .pin site.call
  leave : ∀ t, ProbeCalls.stream x c t = .unpin site.call → t = site.tick 208
  mark : path.contains (181,args "or" ["PINS","@1","-9223372036854775808"]) →
    ∃ e old, x.action (site.index 181) = some e ∧ e.call = site.call ∧ e.thread = site.thread ∧
      e.pc = 181 ∧ e.loc = .pins c ∧ e.access = .bitOr old PhysicalPins.mask

theorem no_empty_sample_after_revival {x : JMM.Execution} (legal : JMM.Legal x) (c sample : Nat)
    (probe : Normal x c) (tickets : x.initial (.starts c) = .word 0) (init : x.initial (.pins c) = .word 0)
    (supported : ProbeCalls.Supported x c) (calls : ∀ t, ProbeCalls.InvocationRules x c probe.site.call t)
    (doneCredit : probe.site.tick 161 < sample) : (JMM.trace x).atTime sample (.pins c) ≠ .word 0 := by
  obtain ⟨budget,rows⟩ := ProbeCalls.reconstruct legal c probe.site.call _ _ (ProbeCalls.stream x c) tickets
    (ProbeCalls.records_of_execution c supported) (fun t => ProbeCalls.discipline_of_invocations (calls t)) probe.enter probe.leave
  have ok := JMM.consistent legal
  have earlier (pc next) (pair : _) := (JMM.rank_order legal (probe.site.fits pc) (probe.site.fits next)).mpr
    (legal.programOrder _ _ (probe.site.fits pc) (probe.site.fits next) (probe.ordered pc next pair))
  have enter : probe.site.tick 38 < probe.site.tick 161 := earlier 38 161 (by simp)
  have leave : probe.site.tick 181 < probe.site.tick 208 := earlier 181 208 (by simp)
  by_cases before : sample ≤ probe.site.tick 208
  · exact Budget.protected_sample budget _ ok c init rows (by omega) before
  · have compiled := List.all_eq_true.mp normal_revival probe.path probe.inner
    simp only [probe.branch,Bool.not_true,Bool.false_or,Bool.and_eq_true] at compiled
    obtain ⟨e,old,atPC,_,_,_,loc,op⟩ := probe.mark compiled.1.2
    rw [←JMM.action_at legal (probe.site.fits 181)] at atPC
    have sealed := seal_kind (rows (probe.site.tick 181)) atPC loc op
    have sticky := mark_sticks budget sealed (show probe.site.tick 181 < sample by omega)
    rw [Budget.physical budget _ ok c init rows sample]
    intro zero
    have room := Nat.le_trans (Budget.good_at budget sample).lifetime (Nat.min_le_left _ _)
    have limit : Budget.limit < PhysicalPins.H := by decide
    have z := (PhysicalPins.zero_test (budget.state sample).pins.marked (show (budget.state sample).pins.count < PhysicalPins.H by omega)).mp
      (congrArg BitVec.toNat (Value.word.inj zero))
    exact Bool.noConfusion (sticky.symm.trans z.1)

private theorem split_at_member {α} {a : α} {xs : List α} (mem : a ∈ xs) :
    ∃ pre tail, xs = pre ++ a::tail := by
  induction mem with
  | head tl => exact ⟨[],tl,rfl⟩
  | tail x _ ih => obtain ⟨pre,after,rfl⟩ := ih; exact ⟨x::pre,after,rfl⟩

/-- For a single checkout ending in an in-place reset, the zero-pin sample
    rules out normally marked revivals from the earlier rights history. Hence
    an old subtractor cannot carry an unattempted zero CAS into the next use. -/
theorem no_old_zero_cas {x : JMM.Execution} (legal : JMM.Legal x)
    {keyed root rs out word cell sample} (run : CheckoutRights.Run keyed (CheckoutRights.initial root) 2 rs out word)
    (decided : out.winners ≠ []) (zero : (JMM.trace x).atTime sample (.pins cell) = .word 0)
    (tickets : x.initial (.starts cell) = .word 0) (init : x.initial (.pins cell) = .word 0)
    (supported : ProbeCalls.Supported x cell)
    (origins : ∀ pre tail holder, rs = pre ++ ⟨.probe holder,0⟩::tail →
      (∃ p : Normal x cell, p.site.tick 161 < sample ∧ ∀ t, ProbeCalls.InvocationRules x cell p.site.call t) ∨
      (∀ r ∈ tail, CheckoutRights.untouched holder r.op)) :
    out.pending = [] := by
  have good := (CheckoutRights.balances run (CheckoutRights.start _ _)).1
  have drained : out.owners = [] := by
    cases good with
    | live none _ _ _ => exact (decided none).elim
    | retired _ empty _ => exact empty
  have clean (r : CheckoutRights.Row) (mem : r ∈ rs) : RearmReturns.noRevival r := by
    unfold RearmReturns.noRevival
    cases eq : r.op <;> try trivial
    rename_i holder
    intro empty
    obtain ⟨pre,tail,atRow⟩ := split_at_member mem
    have whole : rs = pre ++ ⟨.probe holder,0⟩::tail := by cases r; simp_all
    rcases origins pre tail holder whole with ⟨probe,before,invocations⟩ | fault
    · exact no_empty_sample_after_revival legal cell sample probe tickets init supported invocations before zero
    · have stranded := CheckoutRights.stranded pre tail (whole ▸ run) fault
      simp [drained] at stranded
  have debt := RearmReturns.pending_at_handback run clean
  cases good with
  | live none _ _ _ => exact (decided none).elim
  | retired _ _ physical =>
    have nz : word ≠ 0 := by rcases physical with odd | ⟨_,two⟩ <;> omega
    simp [nz] at debt
    cases h : out.pending with
    | nil => rfl
    | cons hd tl => rw [h,List.length_cons] at debt; omega

#print axioms no_old_zero_cas
#print axioms no_empty_sample_after_revival
end RefTracker.Bridge.RevivalPin
