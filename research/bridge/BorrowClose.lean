import Progress
import Synchronization

namespace RefTracker.Bridge.BorrowClose
open Joint

private def args (s : String) (xs : List String) := Term.app s (xs.map Term.atom)

private def throughRelease : Path := [
  (1,args "read owner:Ljava/lang/Thread;" ["this"]), (6,args "ifnonnull yes" ["@1"]),
  (11,.atom "thread"), (14,args "if_acmpeq yes" ["@1","@11"]),
  (28,args "read item:Lreftracker/RefTracker;" ["this"]),
  (34,args "write item:Lreftracker/RefTracker;" ["this","null"]),
  (39,args "write owner:Ljava/lang/Thread;" ["this","null"]),
  (43,args "release" ["@28"])]

def attempts (p : Path) := p.any fun e => match e.2 with
  | .node (.atom "release") _ => true
  | _ => false

/-- The first application call is after the volatile clear. The same prefix is
    executed whether the nested release completes normally or throws. -/
theorem clear_before_call : closeBorrowPaths.all (fun p => !attempts p ||
    (p == throughRelease ++ [(46,.atom "return")] || p == throughRelease ++ [(43,args "throws" ["!43"])])) := by decide

deriving instance DecidableEq for Term

private def ownerStore : Term → Bool
  | .node (.atom name) _ => name.startsWith "write " && name.endsWith "owner:Ljava/lang/Thread;"
  | _ => false

set_option maxRecDepth 16000 in
/-- The constructor publishes the current thread once. Among the compiled
    methods only close can assign this field afterwards. -/
theorem private_writers : Progress.audited.all (fun name => (Progress.library name).elim false (fun m =>
    m.paths.all (fun p =>
      decide (p.filter (fun e => ownerStore e.2) =
        (if name == "init Borrow" then [(13,args "write owner:Ljava/lang/Thread;" ["this","@10"])]
         else if name == "closeBorrow" && attempts p then [(39,args "write owner:Ljava/lang/Thread;" ["this","null"])]
         else []))))) := by decide

/-- These are the bindings of invokevirtual/currentThread/getfield/putfield on
    the successful guard path. Each timestamp names an actual synchronization action. -/
structure Invocation (x : JMM.Execution) (h : Nat) where
  id : Nat
  thread : Nat
  path : Path
  compiled : path ∈ closeBorrowPaths
  readId : Fin x.count
  clearId : Fin x.count
  seen : ∀ (_ : attempts path), ∃ e, x.action readId = some e ∧ e.thread = thread ∧ e.call = id ∧
    e.pc = 1 ∧ e.loc = .owner h ∧ e.access = .read (.ref (some thread))
  cleared : ∀ (_ : attempts path), ∃ e, x.action clearId = some e ∧ e.thread = thread ∧ e.call = id ∧
    e.pc = 39 ∧ e.loc = .owner h ∧ e.access = .write (.ref none)

private def rhs : Term → Term
  | .node _ (.node _ (.node value _)) => value
  | _ => .atom "[]"

/-- Bind a write to its compiled JVM store and operand-stack value. A Java
    constructor executes once for a freshly allocated handle. -/
structure Store where
  name : String
  method : Progress.Method
  path : Path
  pc : Nat
  op : Term
  eval : Term → Value
  listed : name ∈ Progress.audited
  compiled : Progress.library name = some method
  pathIn : path ∈ method.paths
  site : (pc,op) ∈ path
  field : ownerStore op
  literal : eval (.atom "null") = .ref none

private theorem null_after_init (w : Store) (doneInit : w.name ≠ "init Borrow") :
    w.eval (rhs w.op) = .ref none := by
  have audit := List.all_eq_true.mp private_writers w.name w.listed
  rw [w.compiled] at audit
  have path := List.all_eq_true.mp audit w.path w.pathIn
  have member : (w.pc,w.op) ∈ w.path.filter (fun e => ownerStore e.2) :=
    List.mem_filter.mpr ⟨w.site,w.field⟩
  simp only [decide_eq_true_eq] at path
  rw [path] at member
  simp only [beq_iff_eq,doneInit,if_false] at member
  split at member
  · have site : w.pc = 39 ∧ w.op = args "write owner:Ljava/lang/Thread;" ["this","null"] := by simpa using member
    rw [site.2]; exact w.literal
  · contradiction

structure Lifetime (x : JMM.Execution) (h : Nat) where
  born : Nat
  owner : Nat
  first : (JMM.trace x).atTime born (.owner h) = .ref (some owner)
  stores : ∀ t v, born ≤ t → ((JMM.trace x).log (.owner h)).write t = some v →
    ∃ w : Store, w.name ≠ "init Borrow" ∧ w.eval (rhs w.op) = v

private theorem Lifetime.writes {x h} (life : Lifetime x h) (t v) (alive : life.born ≤ t)
    (write : ((JMM.trace x).log (.owner h)).write t = some v) : v = .ref none := by
  obtain ⟨w,afterInit,evaluated⟩ := life.stores t v alive write
  exact evaluated.symm.trans (null_after_init w afterInit)

private theorem successful_read {x h} (ok : JMM.Legal x) (a : Invocation x h) (release : attempts a.path) :
    (JMM.trace x).atTime (JMM.rank x a.readId) (.owner h) = .ref (some a.thread) := by
  obtain ⟨e,ev,_,_,_,loc,op⟩ := a.seen release
  rw [←JMM.action_at ok a.readId.isLt] at ev
  exact loc ▸ read_value (JMM.consistent ok) ev (v:=.ref (some a.thread)) (by simp [op,Access.old])

private theorem same_owner {x h} (ok : JMM.Legal x) (life : Lifetime x h) (a : Invocation x h)
    (alive : life.born ≤ JMM.rank x a.readId) (release : attempts a.path) : a.thread = life.owner := by
  have seen := successful_read ok a release
  have possible := Reuse.stable ((JMM.trace x).log (.owner h))
    (fun v => v = .ref (some life.owner) ∨ v = .ref none) alive (Or.inl life.first)
    (fun t v lo _ w => Or.inr (life.writes t v lo w))
  change _ ∨ _ at possible
  rw [show Reuse.before ((JMM.trace x).log (.owner h)) (JMM.rank x a.readId) = _ from seen] at possible
  simpa using possible

private theorem after_clear {x h} (ok : JMM.Legal x) (life : Lifetime x h) (a b : Invocation x h)
    (alive : life.born ≤ JMM.rank x a.clearId) (left : attempts a.path) (right : attempts b.path)
    (order : x.program a.clearId b.readId) : False := by
  obtain ⟨e,ev,_,_,_,loc,op⟩ := a.cleared left
  rw [←JMM.action_at ok a.clearId.isLt] at ev
  have erased : (JMM.trace x).atTime (JMM.rank x a.clearId+1) (.owner h) = .ref none := by
    exact loc ▸ (by rw [update_same ev,op]; rfl)
  have lt := (JMM.rank_order ok a.clearId.isLt b.readId.isLt).mpr
    (ok.programOrder _ _ a.clearId.isLt b.readId.isLt order)
  have gone := Reuse.stable ((JMM.trace x).log (.owner h)) (· = .ref none) lt erased
    (fun t v lo _ w => life.writes t v (by omega) w)
  simp [show Reuse.before ((JMM.trace x).log (.owner h)) (JMM.rank x b.readId) = _
    from successful_read ok b right] at gone

/-- Two close invocations on the same handle cannot both forward a return.
    Same-thread execution serializes their callback-free read-to-clear prefixes.
    The application can reenter as soon as the first release has been invoked. -/
theorem at_most_once {x h} (ok : JMM.Legal x) (life : Lifetime x h) (a b : Invocation x h)
    (inLife : ∀ v : Invocation x h, v = a ∨ v = b →
      life.born ≤ JMM.rank x v.readId ∧ life.born ≤ JMM.rank x v.clearId)
    (serial : a.thread = b.thread → (a.path == throughRelease ++ [(46,.atom "return")] ||
      a.path == throughRelease ++ [(43,args "throws" ["!43"])]) →
      (b.path == throughRelease ++ [(46,.atom "return")] || b.path == throughRelease ++ [(43,args "throws" ["!43"])]) →
      x.program a.clearId b.readId ∨ x.program b.clearId a.readId) :
    ¬(attempts a.path ∧ attempts b.path) := by
  intro ⟨left,right⟩
  have aBounds := inLife a (Or.inl rfl)
  have bBounds := inLife b (Or.inr rfl)
  have same := (same_owner ok life a aBounds.1 left).trans (same_owner ok life b bBounds.1 right).symm
  have cert (v : Invocation x h) := List.all_eq_true.mp clear_before_call v.path v.compiled
  rcases serial same (by simpa [left] using cert a) (by simpa [right] using cert b) with ab | ba
  · exact after_clear ok life a b aBounds.2 left right ab
  · exact after_clear ok life b a bBounds.2 right left ba

#print axioms at_most_once
end RefTracker.Bridge.BorrowClose
