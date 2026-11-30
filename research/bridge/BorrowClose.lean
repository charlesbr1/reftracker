import Progress
import Synchronization

namespace RefTracker.Bridge.BorrowClose
open Joint

private def args (s : String) (xs : List String) := Term.app s (xs.map Term.atom)

private def throughClear : Path := [
  (1,args "read owner:Ljava/lang/Thread;" ["this"]), (6,args "ifnonnull yes" ["@1"]),
  (11,.atom "thread"), (14,args "if_acmpeq yes" ["@1","@11"]),
  (28,args "read item:Lreftracker/RefTracker;" ["this"]),
  (34,args "write owner:Ljava/lang/Thread;" ["this","null"])]

private def direct : Path := throughClear ++ [
  (39,args "write item:Lreftracker/RefTracker;" ["this","null"]), (59,args "release" ["@28"])]

private def interrupted (pc : Nat) (failed : Bool) : Path :=
  let fault := "!" ++ toString pc
  throughClear ++ [(pc,args "throws" [fault]),
    (48,args "write item:Lreftracker/RefTracker;" ["this","null"]),
    (53,args "cleanup" ["@28",fault])] ++
    (if failed then [(53,args "throws" ["!53"])] else [(57,args "athrow" [fault])])

def attempts (p : Path) := p.any fun e => match e.2 with
  | .node (.atom "release") _ | .node (.atom "cleanup") _ => true
  | _ => false

/-- Each forwarding path clears the owner before its first call, including
    recovery from an Error delivered while clearing the item. -/
theorem clear_before_call : closeBorrowPaths.all (fun p => !attempts p ||
    p.take throughClear.length == throughClear) := by decide

/-- All and only the listed forwarding paths occur. Each calls direct release
    or cleanup once with the saved item. Cleanup itself attempts one return
    (Contracts). Its exceptional exit cannot fall through to direct release. -/
theorem forwarding_paths :
    let expected := [direct ++ [(62,.atom "return")], direct ++ [(59,args "throws" ["!59"])]] ++
      [37,38,39].bind (fun pc => [interrupted pc false, interrupted pc true])
    let actual := closeBorrowPaths.filter attempts
    closeBorrowPaths.all (fun p => attempts p == p.contains (14,args "if_acmpeq yes" ["@1","@11"])) &&
      actual.all expected.contains && expected.all actual.contains := by decide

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
         else if name == "closeBorrow" && attempts p then [(34,args "write owner:Ljava/lang/Thread;" ["this","null"])]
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
    e.pc = 34 ∧ e.loc = .owner h ∧ e.access = .write (.ref none)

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
  · have site : w.pc = 34 ∧ w.op = args "write owner:Ljava/lang/Thread;" ["this","null"] := by simpa using member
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

private theorem stays_closed {x h} (ok : JMM.Legal x) (life : Lifetime x h)
    (clearId : Fin x.count) (e : Event) (ev : x.action clearId = some e)
    (loc : e.loc = .owner h) (op : e.access = .write (.ref none))
    (alive : life.born ≤ JMM.rank x clearId) {t : Nat} (later : JMM.rank x clearId < t) :
    (JMM.trace x).atTime t (.owner h) = .ref none := by
  rw [←JMM.action_at ok clearId.isLt] at ev
  have erased : (JMM.trace x).atTime (JMM.rank x clearId+1) (.owner h) = .ref none := by
    exact loc ▸ (by rw [update_same ev,op]; rfl)
  exact Reuse.stable ((JMM.trace x).log (.owner h)) (· = .ref none) later erased
    (fun t v lo _ w => life.writes t v (by omega) w)

/-- Once the owner clear commits, any later get sees null in its volatile owner
    read. Evaluating its compiled reference comparison then selects the throw,
    even if close has not yet cleared the item or returned the right. -/
theorem get_after_clear {x h} (ok : JMM.Legal x) (life : Lifetime x h)
    (clearId readId : Fin x.count) (clear : Event) (thread call : Nat) (v : Value)
    (write : x.action clearId = some clear) (owner : clear.loc = .owner h)
    (zero : clear.access = .write (.ref none)) (alive : life.born ≤ JMM.rank x clearId)
    (later : JMM.rank x clearId < JMM.rank x readId)
    (load : x.action readId = some ⟨thread,call,1,.owner h,.read v⟩)
    (p : Path) (compiled : p ∈ getBorrowPaths)
    (guardValue : p.contains (7,args "if_acmpeq yes" ["@1","@4"]) = decide (v = .ref (some thread))) :
    p.contains (19,args "athrow" ["@10"]) ∧ ¬p.contains (21,args "read item:Lreftracker/RefTracker;" ["this"]) := by
  have closed := stays_closed ok life clearId clear write owner zero alive later
  rw [←JMM.action_at ok readId.isLt] at load
  have observed := read_value (JMM.consistent ok) load (v:=v) rfl
  change (JMM.trace x).atTime (JMM.rank x readId) (.owner h) = v at observed
  rw [closed] at observed
  subst v
  have paths : getBorrowPaths.all (fun q => q.contains (7,args "if_acmpeq yes" ["@1","@4"]) ||
      (q.contains (19,args "athrow" ["@10"]) && !q.contains (21,args "read item:Lreftracker/RefTracker;" ["this"]))) := by decide
  change p.contains (7,args "if_acmpeq yes" ["@1","@4"]) = false at guardValue
  simpa [guardValue] using List.all_eq_true.mp paths p compiled

private theorem after_clear {x h} (ok : JMM.Legal x) (life : Lifetime x h) (a b : Invocation x h)
    (alive : life.born ≤ JMM.rank x a.clearId) (left : attempts a.path) (right : attempts b.path)
    (order : x.program a.clearId b.readId) : False := by
  obtain ⟨e,ev,_,_,_,loc,op⟩ := a.cleared left
  have lt := (JMM.rank_order ok a.clearId.isLt b.readId.isLt).mpr
    (ok.programOrder _ _ a.clearId.isLt b.readId.isLt order)
  have gone := stays_closed ok life a.clearId e ev loc op alive lt
  simp [successful_read ok b right] at gone

/-- Two close invocations on the same handle cannot both forward a return.
    Same-thread execution serializes their callback-free read-to-clear prefixes.
    The application can reenter as soon as the first release has been invoked. -/
theorem at_most_once {x h} (ok : JMM.Legal x) (life : Lifetime x h) (a b : Invocation x h)
    (inLife : ∀ v : Invocation x h, v = a ∨ v = b →
      life.born ≤ JMM.rank x v.readId ∧ life.born ≤ JMM.rank x v.clearId)
    (serial : a.thread = b.thread → a.path.take throughClear.length == throughClear →
      b.path.take throughClear.length == throughClear →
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

#print axioms get_after_clear
#print axioms forwarding_paths
#print axioms at_most_once
end RefTracker.Bridge.BorrowClose
