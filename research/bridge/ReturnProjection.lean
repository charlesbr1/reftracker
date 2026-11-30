import ReturnMemory

namespace RefTracker.Bridge.ReturnProjection
open CheckoutRights JavaReturns CallbackPrefix

/-- Dynamic invocation identity, shared by the nested retirement and the
    callback instruction of its caller. Handoffs and credits are separate. -/
def callOf : Event → Option Nat
  | .callback id => some id
  | .instruction r => match r.op with
    | .fast _ id _ | .subtract _ id | .zeroCAS id | .shortcut _ id => some id
    | _ => none

private def belongs (id : Nat) (e : Event) := callOf e == some id
def strand (id : Nat) (log : List Event) := log.filter (belongs id)
private def rest (id : Nat) (log : List Event) := log.filter (fun e => !(belongs id e))

/-- The chronological log is supplied once. Only each individual invocation's
    own instructions must match a prefix of its observed compiled path. -/
def Matches (portion : Call → List Event → Prop) (log : List Event) :=
  (∀ e ∈ log, callOf e = none → ∃ r, e = .instruction r ∧ Work r.op) ∧
  (∀ id, (∃ e ∈ log, callOf e = some id) →
    ∃ c : Call, c.id = id ∧ portion c (strand id log))

def Bound := Matches (fun c xs => ∃ n, xs = (events c).take n)
def Complete := Matches (fun c xs => xs = events c)

private theorem partition (id : Nat) (log : List Event) :
    Merge (strand id log) (rest id log) log := by
  induction log with
  | nil => exact .nil
  | cons e es ih =>
    cases yes : belongs id e with
    | false => simpa [strand,rest,List.filter,yes] using Merge.right e ih
    | true => simpa [strand,rest,List.filter,yes] using Merge.left e ih

private theorem other_strand {a b : Nat} (ne : a ≠ b) (log : List Event) :
    strand a (rest b log) = strand a log := by
  induction log with
  | nil => rfl
  | cons e es ih =>
    cases hb : belongs b e <;> cases ha : belongs a e
    · simpa [strand,rest,List.filter,hb,ha] using ih
    · simpa [strand,rest,List.filter,hb,ha] using congrArg (e :: ·) ih
    · simpa [strand,rest,List.filter,hb,ha] using ih
    · have eb := eq_of_beq (show (callOf e == some b) = true from hb)
      have ea := eq_of_beq (show (callOf e == some a) = true from ha)
      exact (ne (Option.some.inj (ea.symm.trans eb))).elim

private theorem rest_bound {portion log} (ok : Matches portion log) (id : Nat) : Matches portion (rest id log) := by
  constructor
  · intro e mem
    exact ok.1 e (List.mem_filter.mp mem).1
  · intro other seen
    obtain ⟨e,mem,tag⟩ := seen
    obtain ⟨inside,keep⟩ := List.mem_filter.mp mem
    have ne : other ≠ id := by intro eq; simp [belongs,tag,eq] at keep
    obtain ⟨c,who,matched⟩ := ok.2 other ⟨e,inside,tag⟩
    exact ⟨c,who,by rwa [other_strand ne]⟩

private theorem length_rest (id : Nat) (es : List Event) : (rest id es).length ≤ es.length := by
  induction es with
  | nil => exact Nat.le_refl 0
  | cons e es ih => cases h : belongs id e <;> simp_all [rest,List.filter] <;> omega

/-- Program-order checks per invocation suffice to reconstruct the interleaving.
    No shuffle, retirement election or global ordering of logical calls is input. -/
private theorem assemble {portion log} (ok : Matches portion log) (P : List Event → Prop)
    (empty : P []) (workStep : ∀ r xs, Work r.op → P xs → P (.instruction r::xs))
    (callStep : ∀ (c : Call) emitted xs all, portion c emitted → Merge emitted xs all → P xs → P all) :
    P log := by
  suffices aux : ∀ fuel (es : List Event), es.length ≤ fuel → Matches portion es → P es from
    aux log.length log (Nat.le_refl _) ok
  intro fuel
  induction fuel with
  | zero =>
    intro es fits _
    cases es with
    | nil => exact empty
    | cons e es => simp at fits
  | succ fuel ih =>
    intro es fits bound
    cases es with
    | nil => exact empty
    | cons e es =>
      simp only [List.length_cons,Nat.succ_le_succ_iff] at fits
      cases tag : callOf e with
      | none =>
        obtain ⟨r,rfl,work⟩ := bound.1 e (.head _) tag
        apply workStep r es work (ih es fits ?_)
        exact ⟨fun v mem => bound.1 v (.tail _ mem),by
          intro id seen
          obtain ⟨v,mem,who⟩ := seen
          obtain ⟨c,rep,part⟩ := bound.2 id ⟨v,.tail _ mem,who⟩
          exact ⟨c,rep,by simpa [strand,belongs,List.filter,tag] using part⟩⟩
      | some id =>
        obtain ⟨c,_,part⟩ := bound.2 id ⟨e,.head _,tag⟩
        have peeled := rest_bound bound id
        have smaller : (rest id (e::es)).length ≤ fuel := by
          simpa [rest,belongs,List.filter,tag] using Nat.le_trans (length_rest id es) fits
        have merged := partition id (e::es)
        exact callStep c _ _ _ part merged (ih _ smaller peeled)

theorem reconstruct {log : List Event} (bound : Bound log) : Running log :=
  assemble bound Running .nil (fun r _ ok tail => .work r ok tail) (by
    intro c emitted xs all part order other
    obtain ⟨n,rfl⟩ := part
    exact .invocation c n other order)

theorem completed {log : List Event} (bound : Complete log) : Calls (physical log) (count log) :=
  assemble bound (fun xs => Calls (physical xs) (count xs)) Calls.nil
    (fun r _ ok tail => Calls.work r ok tail) (by
      intro c emitted xs all same order other
      subst emitted
      obtain ⟨physicalOrder,number⟩ := memory_merge order
      rw [(full c).1] at physicalOrder
      rw [number,(full c).2]
      exact .invocation c other physicalOrder)

theorem callbacks {x : JMM.Execution} (legal : JMM.Legal x) (k : Bool) (cell t root : Nat)
    (log : List Event) (start : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (record : ReturnMemory.Recorded (JMM.trace x) cell t (physical log))
    (client : PendingReturns.Client k (initial root) (physical log)) (bound : Bound log) :
    count log ≤ 1 ∧ (0 < count log → (ReturnMemory.finalBook (initial root) (physical log)).owners = []) :=
  ReturnMemory.prefix_callbacks legal k cell t root log start record client (reconstruct bound)

private theorem select_append (id) (xs ys : List Event) :
    strand id (xs ++ ys) = strand id xs ++ strand id ys := by
  induction xs with
  | nil => rfl
  | cons e xs ih => cases h : belongs id e <;> simp_all [strand,List.filter,h]

private theorem marker {id : Nat} (rs : List Row) (xs ys : List Event) (send : Bool)
    (eq : xs ++ .callback id :: ys = rs.map Event.instruction ++
      (if send then [.callback id] else [])) :
    xs = rs.map Event.instruction ∧ send = true := by
  induction rs generalizing xs with
  | nil =>
    cases send <;> cases xs <;> simp_all
  | cons r rs ih =>
    cases xs with
    | nil => simp at eq
    | cons e xs =>
      obtain ⟨rfl,tail⟩ := List.cons.inj eq
      obtain ⟨pre,yes⟩ := ih xs tail
      exact ⟨congrArg (Event.instruction r :: ·) pre,yes⟩

private theorem winning_row (owner id : Nat) (v : Inputs) (f : Form)
    (valid : obeys v f) (wins : total weight (rows owner id v f) > 0) :
    ∃ r ∈ rows owner id v f, elected r = [id] := by
  cases f with
  | sole => exact ⟨_,.head _,rfl⟩
  | fast last =>
    obtain ⟨hit,_⟩ := valid
    by_cases two : v.snap = 2
    · exact ⟨_,.head _,by simp [elected,hit,two]⟩
    · simp [total,rows,weight,elected,hit,two] at wins
  | sub =>
    obtain ⟨miss,_⟩ := valid
    simp [total,rows,weight,elected,miss] at wins
  | zero won =>
    obtain ⟨miss,_,_⟩ := valid
    by_cases zero : v.zeroOld = 0
    · exact ⟨_,.tail _ (.tail _ (.head _)),by simp [elected,zero]⟩
    · simp [total,rows,weight,elected,miss,zero] at wins

/-- A callback at any position is preceded by its own invocation's winning
    instruction. Global cardinality alone cannot identify a stray dispatch. -/
theorem dispatch_origin (id : Nat) (pre post : List Event)
    (bound : Bound (pre ++ .callback id :: post)) :
    ∃ r, Event.instruction r ∈ pre ∧ elected r = [id] := by
  have present : Event.callback id ∈ pre ++ .callback id :: post := List.mem_append_of_mem_right pre (.head _)
  obtain ⟨c,who,n,path⟩ := bound.2 id ⟨_,present,rfl⟩
  have same := List.take_append_drop n (events c)
  rw [←path,select_append] at same
  have head : strand id (.callback id :: post) = .callback id :: strand id post := by
    simp [strand,List.filter,belongs,callOf]
  rw [head,List.append_assoc] at same
  have whole : strand id pre ++ .callback id :: (strand id post ++ (events c).drop n) =
      c.actions.map Event.instruction ++ (if decide (dispatches c.parent ≠ 0) then [.callback id] else []) := by
    simpa [events,who,ite_not] using same
  obtain ⟨before,send⟩ := marker _ _ _ _ whole
  have positive : dispatches c.parent > 0 := by
    have nz := of_decide_eq_true send
    omega
  rw [(call_counts c).1] at positive
  obtain ⟨r,mem,election⟩ := winning_row c.owner c.id c.input (form c.child) c.branches positive
  have inSlice : Event.instruction r ∈ strand id pre := by
    rw [before]; exact List.mem_map.mpr ⟨r,mem,rfl⟩
  exact ⟨r,(List.mem_filter.mp inSlice).1,who ▸ election⟩

/-- A path index refers to the inventory replayed from the actual class file.
    Frame observations include the raw snapshot, CAS and subtraction values. -/
structure Descriptor where
  parent : Nat
  child : Nat
  holder : Nat
  seen : Inputs

private instance (v : Inputs) (f : Form) : Decidable (obeys v f) := by
  cases f <;> unfold obeys <;> infer_instance

/-- Check the parent branch against its child and validate all branch operands
    before admitting this frame. No proof about the checkout is supplied. -/
private def frame (id : Nat) (d : Descriptor) : Option Call :=
  if outer : d.parent < releasePaths.length then
    if inner : d.child < retirePaths.length then
      let p := releasePaths.get ⟨_,outer⟩
      let q := retirePaths.get ⟨_,inner⟩
      if returns : parentTrue p = Contracts.wins q then
        if branches : obeys d.seen (form q) then
          some ⟨p,q,d.holder,id,d.seen,List.get_mem _ _ outer,List.get_mem _ _ inner,returns,branches⟩
        else none
      else none
    else none
  else none

private theorem frame_id {id d c} (got : frame id d = some c) : c.id = id := by
  unfold frame at got
  simp only [] at got
  repeat' split at got
  all_goals first | contradiction | cases Option.some.inj got; rfl

private theorem work {e : Event} (kind : callOf e = none) : ∃ r, e = .instruction r ∧ Work r.op := by
  cases e with
  | callback => contradiction
  | instruction r =>
    refine ⟨r,rfl,?_⟩
    cases op : r.op with
    | handoff => exact .handoff _ _
    | skip => exact .skip
    | retain =>
      exact .retain _ _ (ownedPaths.get ⟨0,by decide⟩) (List.get_mem _ _ _) (by decide)
    | probe =>
      exact .probe _ (probePaths.get ⟨5,by decide⟩) (List.get_mem _ _ _) (by decide)
    | rearm =>
      exact .rearm (retirePaths.get ⟨1,by decide⟩) (List.get_mem _ _ _) (by decide)
    | _ => simp [callOf,op] at kind

private def agrees (finished : Bool) (actual : List Event) (c : Call) :=
  if finished then decide (actual = events c) else decide (actual = (events c).take actual.length)

/-- Compare the observed per-invocation slices with the compiled paths. A paused
    invocation may end anywhere. In complete mode every slice must reach its end. -/
def check (finished : Bool) (frames : Nat → Option Descriptor) (log : List Event) : Bool :=
  log.all fun e => match callOf e with
    | none => true
    | some id => ((frames id).bind (frame id)).any (agrees finished (strand id log))

theorem checked {finished frames log} (ok : check finished frames log = true) :
    Matches (fun c xs => if finished then xs = events c else ∃ n, xs = (events c).take n) log := by
  refine ⟨fun _ _ => work,?_⟩
  intro id seen
  obtain ⟨e,mem,tag⟩ := seen
  have test := List.all_eq_true.mp ok e mem
  simp only [tag] at test
  cases d : frames id with
  | none => simp [d,Option.any] at test
  | some desc =>
    cases f : frame id desc with
    | none => simp [d,f,Option.any] at test
    | some c =>
      refine ⟨c,frame_id f,?_⟩
      cases finished with
      | true => simpa [d,f,Option.any,agrees] using test
      | false => exact ⟨_,by simpa [d,f,Option.any,agrees] using test⟩


#print axioms dispatch_origin

#print axioms callbacks
end RefTracker.Bridge.ReturnProjection
