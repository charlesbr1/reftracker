import ProbeCalls
import Synchronization

namespace RefTracker.Bridge.ProbeCalls
open Joint

/-- A transition is identified by the actual receiver, atomic operands and
    dynamic invocation. An unrecorded fault exit may discard a pending precheck.
    It has no write to either field. -/
def quiet (tr : Trace) (c t : Nat) :=
  (tr.log (.pins c)).write t = none ∧ (tr.log (.starts c)).write t = none

def EventAt (tr : Trace) (t id : Nat) (l : Loc) (op : Access) :=
  ∃ e, tr.event t = some e ∧ e.call = id ∧ e.loc = l ∧ e.access = op

def Recorded (tr : Trace) (c t : Nat) : Action → Prop
  | .check id => ∃ w, Budget.valid w ∧ EventAt tr t id (.starts c) (.read (.word w))
  | .issue id => ∃ w, EventAt tr t id (.starts c) (.add w 1)
  | .pin id => ∃ w, EventAt tr t id (.pins c) (.add w 1)
  | .unpin id => ∃ w, EventAt tr t id (.pins c) (.add w (-1))
  | .seal => ∃ id w, EventAt tr t id (.pins c) (.bitOr w PhysicalPins.mask)
  | .skip | .abandon _ => quiet tr c t

private theorem other {tr t id l op} (evt : EventAt tr t id l op) {m} (diff : l ≠ m) :
    (tr.log m).write t = none := by
  obtain ⟨e,atE,_,loc,_⟩ := evt
  simp [Trace.log,atE,loc,diff]

private theorem raw {tr c t a} (mine : Nat) (evt : Recorded tr c t a) :
    Budget.Row tr (.pins c) t (Budget.pinOp (kind mine a)) ∧
    Budget.Row tr (.starts c) t (if kind mine a = .ticket then .plus else .none) := by
  cases a with
  | abandon | skip => exact evt
  | check id =>
    obtain ⟨w,_,atE⟩ := evt
    refine ⟨other atE (by intro h; cases h),?_⟩
    obtain ⟨e,atE,_,loc,op⟩ := atE
    simp [kind,Budget.Row,Trace.log,atE,loc,op,Access.written]
  | issue id =>
    obtain ⟨w,atE⟩ := evt
    have noPins := other atE (m:=.pins c) (by intro h; cases h)
    obtain ⟨e,ev,_,loc,op⟩ := atE
    exact ⟨noPins,e,w,ev,loc,op⟩
  | seal =>
    obtain ⟨id,w,atE⟩ := evt
    have noStarts := other atE (m:=.starts c) (by intro h; cases h)
    obtain ⟨e,ev,_,loc,op⟩ := atE
    exact ⟨⟨e,w,ev,loc,op⟩,noStarts⟩
  | pin id | unpin id =>
    obtain ⟨v,atE⟩ := evt
    have quietStarts := other atE (m:=.starts c) (by intro h; cases h)
    obtain ⟨e,ev,_,loc,op⟩ := atE
    by_cases eq : id = mine <;> simp only [kind,eq,↓reduceIte,Budget.pinOp] <;>
      exact ⟨⟨e,v,ev,loc,op⟩,quietStarts⟩

/-- Local invocation obligations. For prechecks only the bound on simultaneous
    live callers remains here. The comparison with the lifetime ticket limit is
    derived from the physical read and the JMM, even when other callers intervene. -/
def Discipline (mine : Nat) (b : Calls) (a : Action) : Prop :=
  match a with
  | .check _ => b.checked.length+1 ≤ Budget.threads
  | _ => localStep mine b a

private theorem local_of_raw {tr c t a b mine} (ordered : Consistent tr)
    (record : Recorded tr c t a) (ok : Discipline mine b a)
    (good : Budget.Good (aggregate b))
    (same : tr.atTime t (.starts c) = .word (Budget.bits b.issued)) :
    localStep mine b a := by
  cases a with
  | check i =>
    obtain ⟨w,accepted,e,evt,_,loc,op⟩ := record
    have seen := read_value ordered evt (v:=.word w) (by simp [op,Access.old])
    rw [loc,same] at seen
    apply And.intro _ ok
    exact (Budget.gate_exact good).mp ((Value.word.inj seen).symm ▸ accepted)
  | abandon | issue | pin | unpin | seal | skip => exact ok

private theorem prefixes {tr : Trace} (ordered : Consistent tr) (c mine : Nat) (as : Nat → Action)
    (zero : tr.initial (.starts c) = .word 0) (ev : ∀ t, Recorded tr c t (as t))
    (calls : ∀ t, Discipline mine (book mine as t) (as t)) (t : Nat) :
    Budget.Good (aggregate (book mine as t)) ∧
    tr.atTime t (.starts c) = .word (Budget.bits (book mine as t).issued) := by
  induction t with
  | zero => exact ⟨Budget.startGood,zero⟩
  | succ n ih =>
    have loc := local_of_raw ordered (ev n) (calls n) ih.1 ih.2
    have g := Budget.preserved _ ih.1 (legal_step loc)
    rw [←commutes loc] at g
    refine ⟨g,?_⟩
    have result := Budget.row_step ordered (raw mine (ev n)).2 ih.2
    cases k : as n <;> simp [book,k,kind,next,Budget.applyWord] at result ⊢ <;> try exact result
    all_goals try (rename_i id; by_cases eq : id = mine <;> simpa [eq] using result)
    rw [result]
    apply congrArg Value.word
    apply BitVec.eq_of_toNat_eq
    have legal := legal_step loc
    rw [k] at legal
    have after := Budget.issued_exact g
    rw [k] at after
    exact (Budget.increment_exact ih.1 legal).trans after.symm

/-- Build the non-wrap history and the correspondence of every pin RMW from
    a single JMM prefix and the individual calls' recorded effects. -/
theorem reconstruct {x : JMM.Execution} (legal : JMM.Legal x) (c mine enter leave : Nat)
    (as : Nat → Action) (zero : x.initial (.starts c) = .word 0)
    (recorded : ∀ t, Recorded (JMM.trace x) c t (as t))
    (calls : ∀ t, Discipline mine (book mine as t) (as t))
    (start : as enter = .pin mine) (stop : ∀ t, as t = .unpin mine → t = leave) :
    ∃ h : Budget.History enter leave,
      ∀ t, Budget.Row (JMM.trace x) (.pins c) t (Budget.pinOp (h.kind t)) := by
  have ok := JMM.consistent legal
  have all (t) := prefixes ok c mine as zero recorded calls t
  let h := history mine enter leave as
    (fun t => local_of_raw ok (recorded t) (calls t) (all t).1 (all t).2) start stop
  exact ⟨h,fun t => (raw mine (recorded t)).1⟩

end RefTracker.Bridge.ProbeCalls
