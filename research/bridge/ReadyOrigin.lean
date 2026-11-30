import Exclusive
import CounterDecoder
import Refinement

namespace RefTracker.Bridge.ReadyOrigin
open Joint CheckoutRights

def electedAt (tr : Trace) (c t : Nat) : Option Nat :=
  match tr.event t with
  | none => none
  | some e => if e.loc = .rights c ∧
      ((e.pc = 83 ∧ e.access = .cas (.word 2) (.word 2) (.word 1) true) ∨
       (e.pc = 123 ∧ e.access = .cas (.word 0) (.word 0) (.word 1) true))
    then some e.call else none

def readyAt (tr : Trace) (c t : Nat) : Option Nat :=
  match tr.event t with
  | none => none
  | some e => if e.loc = .rights c ∧ e.pc = 201 ∧ e.access = .write (.word 2) then some e.call else none

def Closed (tr : Trace) (c t : Nat) :=
  ∃ w : Word, tr.atTime t (.rights c) = .word w ∧ w.toNat % 2 = 1

private theorem acquires {tr : Trace} (ok : Consistent tr) {c t id}
    (h : electedAt tr c t = some id) : ¬Closed tr c t ∧ Closed tr c (t+1) := by
  cases ev : tr.event t with
  | none => simp [electedAt,ev] at h
  | some e =>
    simp only [electedAt,ev,Option.some_bind] at h
    split at h
    · rename_i win
      obtain ⟨loc,types⟩ := win
      rcases types with ⟨_,v⟩ | ⟨_,v⟩
      all_goals
        have old := read_value ok ev (by rw [v]; rfl)
        have change := update_same ev
        rw [loc] at old
        rw [loc,v] at change
        refine ⟨?_,1,change,by decide⟩
        rintro ⟨w,atWord,odd⟩
        rw [old] at atWord
        cases atWord; contradiction
    · contradiction

private theorem keeps_bit (r : Row) (odd : r.before % 2 = 1) (other : r.op ≠ .rearm) :
    wordAfter r.before r.op % 2 = 1 := by
  obtain ⟨op,w⟩ := r
  cases op <;> simp_all [wordAfter,modulus] <;> repeat' split
  all_goals simp_all [Nat.mod_mod_of_dvd _ (show 2 ∣ 18446744073709551616 by decide)] <;> omega

private theorem stable {tr : Trace} (ok : Consistent tr) {c t}
    (physical : CounterDecoder.Tick tr c t) (closed : Closed tr c t)
    (unchanged : readyAt tr c t = none) : Closed tr c (t+1) := by
  obtain ⟨w,old,odd⟩ := closed
  cases physical with
  | quiet gap =>
    refine ⟨w,?_,odd⟩
    change ((tr.log (.rights c)).write t).getD _ = _
    rw [gap]; exact old
  | instruction r seen =>
    obtain ⟨pre,post⟩ := ReturnMemory.row_effect ok seen
    have bound := seen.1
    have eq := congrArg BitVec.toNat (Value.word.inj (old.symm.trans pre))
    rw [BitVec.toNat_ofNat,Nat.mod_eq_of_lt bound] at eq
    rw [eq] at odd
    refine ⟨_,post,?_⟩
    have nonreset : r.op ≠ .rearm := by
      intro same
      obtain ⟨a,n⟩ := r
      change a = .rearm at same
      subst a
      obtain ⟨_,_,e,ev,loc,pc,_,op⟩ := seen
      simp [readyAt,ev,loc,pc,op] at unchanged
    have bit := keeps_bit r odd nonreset
    rw [BitVec.toNat_ofNat]
    unfold modulus at *
    omega

/-- From a single cell's entire trace, each ready-word store sees a closed
    counter and has exactly one as-yet-unrearmed winning invocation. The low
    bit proof includes every 64-bit wrap. No loan or owner labels enter. -/
theorem elected_origin {x : JMM.Execution} (legal : JMM.Legal x) (c : Nat)
    (physical : ∀ t, Nonempty (CounterDecoder.Tick (JMM.trace x) c t))
    (paired : ∀ t id, readyAt (JMM.trace x) c t = some id →
      Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id t)
    {id t} (winner : Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id t) :
    Closed (JMM.trace x) c t ∧ ∀ j, Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) j t → j = id := by
  have ok := JMM.consistent legal
  apply exclusive (electedAt _ c) (readyAt _ c) (Closed _ c) (fun _ _ h => acquires ok h) paired t _ id winner
  intro k _ exit
  exact exit.2.1 ((physical k).elim (fun phys => stable ok phys exit.1 exit.2.2))

theorem ready_origin {x : JMM.Execution} (legal : JMM.Legal x) (c : Nat)
    (physical : ∀ t, Nonempty (CounterDecoder.Tick (JMM.trace x) c t))
    (paired : ∀ t id, readyAt (JMM.trace x) c t = some id →
      Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id t)
    {id t} (store : readyAt (JMM.trace x) c t = some id) :
    Closed (JMM.trace x) c t ∧ ∀ j, Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) j t → j = id :=
  elected_origin legal c physical paired (paired t id store)

private def args (op : String) (xs : List String) := Term.app op (xs.map Term.atom)
private def reset (p : Path) := p.contains (201,args "set" ["RIGHTS","@1","2"])
private def fast (p : Path) :=
  p.contains (83,args "cas" ["RIGHTS","@1","@6","1"]) &&
  p.contains (15,.app "ifne no" [args "lcmp" ["@6","2"]]) &&
  p.contains (86,args "ifeq no" ["@83"])
private def slow (p : Path) :=
  p.contains (123,args "cas" ["RIGHTS","@1","0","1"]) && p.contains (126,args "ifne yes" ["@123"])

set_option maxRecDepth 16000 in
private theorem instructions : retirePaths.all (fun p => !reset p || (fast p || slow p)) := by decide

/-- Bind the local branch operands to the physical CAS in one JVM frame. The
    sample and the store have not been assigned to any checkout. -/
structure Frame (x : JMM.Execution) (cell id store : Nat) where
  site : Sites x
  path : Path
  belongs : path ∈ retirePaths
  atStore : reset path
  endTick : site.tick 201 = store
  sampleOrder : x.program (site.index 166) (site.index 201)
  branches : ∀ pc, (pc = 83 ∧ fast path ∨ pc = 123 ∧ slow path) →
    x.program (site.index pc) (site.index 166) ∧
    ∃ e, x.action (site.index pc) = some e ∧ e.loc = .rights cell ∧ e.call = id ∧ e.pc = pc ∧
      e.access = .cas (.word (if pc = 83 then 2 else 0)) (.word (if pc = 83 then 2 else 0)) (.word 1) true
  once : ∀ k, readyAt (JMM.trace x) cell k = some id → k = store

theorem owed_at_sample {x} (legal : JMM.Legal x) {c id store} (f : Frame x c id store) :
    Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id (f.site.tick 166) ∧
    Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id store := by
  have before (a b) (h : x.program (f.site.index a) (f.site.index b)) :=
    (JMM.rank_order legal (f.site.fits a) (f.site.fits b)).mpr
      (legal.programOrder _ _ (f.site.fits a) (f.site.fits b) h)
  have after : f.site.tick 166 < store := by
    have h : f.site.tick 166 < f.site.tick 201 := before 166 201 f.sampleOrder
    exact Nat.lt_of_lt_of_le h (Nat.le_of_eq f.endTick)
  have cert := List.all_eq_true.mp instructions f.path f.belongs
  simp only [f.atStore,Bool.not_true,Bool.false_or,Bool.or_eq_true] at cert
  have atPC : ∃ pc, (pc = 83 ∧ fast f.path ∨ pc = 123 ∧ slow f.path) :=
    cert.elim (fun h => ⟨83,.inl ⟨rfl,h⟩⟩) (fun h => ⟨123,.inr ⟨rfl,h⟩⟩)
  obtain ⟨pc,pcKind⟩ := atPC
  obtain ⟨order,e,ev,loc,call,offset,op⟩ := f.branches pc pcKind
  have earlier : f.site.tick pc < f.site.tick 166 := before pc 166 order
  rw [←JMM.action_at legal (f.site.fits pc)] at ev
  have won : electedAt (JMM.trace x) c (f.site.tick pc) = some id := by
    rcases pcKind with ⟨rfl,_⟩ | ⟨rfl,_⟩ <;> simp [electedAt,Sites.tick,ev,loc,call,op,offset]
  have unpaid (t) (hi : t ≤ store) (lo : f.site.tick pc < t) :
      Owed (electedAt (JMM.trace x) c) (readyAt (JMM.trace x) c) id t :=
    ⟨_,lo,won,fun k _ lt h => by have := f.once k h; omega⟩
  exact ⟨unpaid _ (by omega) earlier,unpaid _ (by omega) (by omega)⟩

theorem sample_closed {x} (legal : JMM.Legal x) (c : Nat)
    (physical : ∀ t, Nonempty (CounterDecoder.Tick (JMM.trace x) c t))
    (frames : ∀ t id, readyAt (JMM.trace x) c t = some id → Nonempty (Frame x c id t))
    {id store} (f : Frame x c id store) :
    Closed (JMM.trace x) c (f.site.tick 166) :=
  (elected_origin legal c physical (fun t i h =>
    (frames t i h).elim (fun v => (owed_at_sample legal v).2)) (owed_at_sample legal f).1).1

#print axioms ready_origin
#print axioms sample_closed
end RefTracker.Bridge.ReadyOrigin
