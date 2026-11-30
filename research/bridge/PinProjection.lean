import JointHistory

namespace RefTracker.Bridge.Joint

/-- Zero-based encodings of positive java.lang.Thread identifiers. -/
abbrev threadCount : Nat := PhysicalPins.H - 1
abbrev Tid := Fin threadCount

inductive PinOp where
  | enter (id : Tid) | leave (id : Tid) | mark | idle

structure Book where
  live : Nat → Bool
  marked : Bool

def put (f : Nat → Bool) (i : Nat) (v : Bool) :=
  fun j => if j = i then v else f j

def advance (b : Book) : PinOp → Book
  | .enter i => {b with live := put b.live i.val true}
  | .leave i => {b with live := put b.live i.val false}
  | .mark => {b with marked := true}
  | .idle => b

def book (ops : Nat → PinOp) : Nat → Book
  | 0 => ⟨fun _ => false,false⟩
  | t+1 => advance (book ops t) (ops t)

def pop (f : Nat → Bool) : Nat → Nat
  | 0 => 0
  | n+1 => pop f n + (if f n then 1 else 0)

private theorem pop_bound (f) (n) : pop f n ≤ n := by
  induction n with
  | zero => exact Nat.zero_le _
  | succ n ih => simp only [pop]; split <;> omega

private theorem pop_zero (n) : pop (fun _ => false) n = 0 := by
  induction n with
  | zero => rfl
  | succ n ih => simp [pop,ih]

private theorem pop_outside (f i v n) (h : n ≤ i) :
    pop (put f i v) n = pop f n := by
  induction n with
  | zero => rfl
  | succ n ih =>
    simp only [pop,put,if_neg (show n ≠ i by omega)]
    rw [ih (by omega)]

private theorem pop_bit (f i n) (h : i < n) :
    pop (put f i true) n = pop (put f i false) n + 1 := by
  induction n with
  | zero => omega
  | succ n ih =>
    by_cases eq : n = i
    · subst i; simp [pop,pop_outside f n true n (by omega),pop_outside f n false n (by omega),put]
    · have sub := ih (by omega)
      simp only [pop,put,if_neg eq]
      omega

private theorem put_same (f : Nat → Bool) (i : Nat) : put f i (f i) = f := by
  funext j; by_cases h : j = i <;> simp [put,h]

private def packed (b : Book) := PhysicalPins.pack b.marked (pop b.live threadCount)

def bracketed (ops : Nat → PinOp) := ∀ t, match ops t with
  | .enter i => (book ops t).live i.val = false
  | .leave i => (book ops t).live i.val = true
  | _ => True

private def wordStep (w : Word) : PinOp → Word
  | .enter _ => w+1
  | .leave _ => w-1
  | .mark => w ||| PhysicalPins.mask
  | .idle => w

private theorem encode_step (ops : Nat → PinOp) (h : bracketed ops) (t) :
    packed (book ops (t+1)) = wordStep (packed (book ops t)) (ops t) := by
  let b := book ops t
  have bounded : pop b.live threadCount < PhysicalPins.H :=
    Nat.lt_of_le_of_lt (pop_bound _ _) (by decide)
  have legal := h t
  cases eq : ops t with
  | idle => simp [book,eq,advance,wordStep]
  | mark => simpa [book,eq,advance,wordStep,packed,b] using
      (PhysicalPins.mark b.marked bounded).symm
  | enter i =>
    have off : b.live i.val = false := by simpa [eq,b] using legal
    have unchanged := put_same b.live i.val
    rw [off] at unchanged
    have change := pop_bit b.live i.val threadCount i.isLt
    rw [unchanged] at change
    have cap : pop b.live threadCount+1 < PhysicalPins.H := by
      have := pop_bound (put b.live i.val true) threadCount
      exact change ▸ Nat.lt_of_le_of_lt this (by decide : threadCount < PhysicalPins.H)
    apply BitVec.eq_of_toNat_eq
    show (packed (advance b (ops t))).toNat = (wordStep (packed b) (.enter i)).toNat
    simp only [eq,advance,packed,wordStep,change,PhysicalPins.decoded _ cap]
    exact (PhysicalPins.pin b.marked (p:=pop b.live threadCount+1) cap (by omega)).symm
  | leave i =>
    have on : b.live i.val = true := by simpa [eq,b] using legal
    have unchanged := put_same b.live i.val
    rw [on] at unchanged
    have change := pop_bit b.live i.val threadCount i.isLt
    rw [unchanged] at change
    have cap : pop (put b.live i.val false) threadCount < PhysicalPins.H := Nat.lt_of_le_of_lt (pop_bound _ _) (by decide : threadCount < PhysicalPins.H)
    apply BitVec.eq_of_toNat_eq
    show (packed (advance b (ops t))).toNat = (wordStep (packed b) (.leave i)).toNat
    simp only [eq,advance,packed,wordStep,PhysicalPins.decoded _ cap]
    rw [PhysicalPins.unpin b.marked (p:=pop b.live threadCount) bounded (by omega) (by omega)]
    omega

/-- Identification of the events for one physical cell. An idle step may include
    a read of pins, or a write to any other location in the same trace. -/
def PinRow (tr : Trace) (c t : Nat) : PinOp → Prop
  | .idle => (tr.log (.pins c)).write t = none
  | .enter i => ∃ e v, tr.event t = some e ∧ e.thread = i.val+1 ∧ e.loc = .pins c ∧ e.access = .add v 1
  | .leave i => ∃ e v, tr.event t = some e ∧ e.thread = i.val+1 ∧ e.loc = .pins c ∧ e.access = .add v (-1)
  | .mark => ∃ e v, tr.event t = some e ∧ e.loc = .pins c ∧ e.access = .bitOr v PhysicalPins.mask

theorem physical_book {tr : Trace} (ok : Consistent tr) (c : Nat) (ops : Nat → PinOp)
    (initial : tr.initial (.pins c) = .word 0) (rows : ∀ t, PinRow tr c t (ops t))
    (legal : bracketed ops) (t : Nat) :
    tr.atTime t (.pins c) = .word (packed (book ops t)) := by
  induction t with
  | zero => simpa [Trace.atTime,Reuse.before,Trace.log,packed,book,pop_zero,PhysicalPins.pack,PhysicalPins.base] using initial
  | succ n ih =>
    rw [encode_step ops legal n]
    have layout := rows n
    cases k : ops n with
    | idle =>
      have empty : (tr.log (.pins c)).write n = none := by simpa [k,PinRow] using layout
      change ((tr.log (.pins c)).write n).getD (tr.atTime n (.pins c)) = _
      simpa [empty,wordStep] using ih
    | enter i =>
      rw [k] at layout
      obtain ⟨e,v,h,_,loc,act⟩ := layout
      have ⟨seen,written⟩ := add_result ok h act
      rw [loc,ih] at seen
      rw [loc] at written
      simpa [wordStep,Value.word.inj seen] using written
    | leave i =>
      rw [k] at layout
      obtain ⟨e,v,h,_,loc,act⟩ := layout
      have ⟨seen,written⟩ := add_result ok h act
      rw [loc,ih] at seen
      rw [loc] at written
      simpa [wordStep,Value.word.inj seen] using written
    | mark =>
      rw [k] at layout
      obtain ⟨e,v,h,loc,act⟩ := layout
      have seen := read_value ok h (v:=.word v) (by simp [act,Access.old])
      rw [loc,ih] at seen
      rw [←loc,update_same h,act]
      simp [wordStep,Access.written,Value.word.inj seen]

private theorem member_count (f : Nat → Bool) (i : Tid) (on : f i = true) : 0 < pop f threadCount := by
  have h := pop_bit f i.val threadCount i.isLt
  have same := put_same f i.val
  rw [on] at same
  rw [same] at h
  omega

theorem empty_sample {tr : Trace} (ok : Consistent tr) (c : Nat) (ops : Nat → PinOp)
    (initial : tr.initial (.pins c) = .word 0) (rows : ∀ t, PinRow tr c t (ops t))
    (legal : bracketed ops) {t e} (sample : tr.event t = some e) (loc : e.loc = .pins c)
    (read : e.access = .read (.word 0)) :
    (book ops t).marked = false ∧ ∀ i : Tid, (book ops t).live i = false := by
  have seen := read_value ok sample (v:=.word 0) (by simp [read,Access.old])
  rw [loc, physical_book ok c ops initial rows legal] at seen
  have raw := congrArg BitVec.toNat (Value.word.inj seen)
  have cap := Nat.lt_of_le_of_lt (pop_bound (book ops t).live threadCount) (by decide : threadCount < PhysicalPins.H)
  obtain ⟨mark,zero⟩ := (PhysicalPins.zero_test _ cap).mp raw
  refine ⟨mark,fun i => ?_⟩
  cases h : (book ops t).live i with
  | false => rfl
  | true => have := member_count _ i h; omega

def changes (op : PinOp) (id : Tid) : Prop :=
  match op with
  | .enter other | .leave other => other = id
  | _ => False

/-- Once this call has pinned, events of other threads (including marks) cannot
    remove its contribution. The interval can end in the middle of a call. -/
theorem stays_pinned {ops : Nat → PinOp} {id : Tid} {start stop : Nat}
    (enters : ops start = .enter id) (earlier : start < stop)
    (noOwnChange : ∀ n, start < n → n < stop → ¬ changes (ops n) id) :
    (book ops stop).live id = true := by
  induction stop with
  | zero => omega
  | succ n ih =>
    by_cases eq : start = n
    · subst n; simp [book,enters,advance,put]
    · have h : start < n := by omega
      have on := ih h (fun t a b => noOwnChange t a (by omega))
      have other := noOwnChange n h (by omega)
      cases k : ops n with
      | idle | mark => simpa [book,k,advance] using on
      | enter i | leave i =>
        have diff : id.val ≠ i.val := by
          intro same
          apply other
          simpa [changes,k] using (Fin.ext same).symm
        simpa [book,k,advance,put,diff] using on

/-- A set bit is permanent on this physical cell, across every other pin event. -/
theorem mark_sticky {ops : Nat → PinOp} {a b : Nat} (le : a ≤ b) (set : (book ops a).marked = true) :
    (book ops b).marked = true := by
  induction b with
  | zero =>
    have eq : a = 0 := by omega
    simpa [eq] using set
  | succ n ih =>
    by_cases eq : a = n+1
    · simpa [eq] using set
    · have prev := ih (by omega)
      cases op : ops n <;> simp [book,op,advance,prev]

end RefTracker.Bridge.Joint
