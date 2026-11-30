import Lean

namespace RefTracker.Bridge.CheckoutRights

abbrev modulus := 2^64
abbrev half := 2^63

/-- Ghost owner labels may represent threads, tasks or a right in transit.
    Repeated labels are distinct credits held by the same recipient. -/
structure Book where
  owners : List Nat
  pending : List Nat
  winners : List Nat
  rearmed : Bool
  deriving Repr

inductive Op where
  | handoff (src dst : Nat)
  | retain (holder credits : Nat)
  | probe (holder : Nat)
  | fast (holder call seen : Nat)
  | subtract (holder call : Nat)
  | zeroCAS (call : Nat)
  | shortcut (holder call : Nat)
  | rearm | skip
  deriving DecidableEq

def initial (root : Nat) : Book := ⟨[root],[],[],false⟩

/-- The input word is the actual pre-operation value. A failed CAS spends
    nothing; the subtraction on its fallback path spends the caller's right. -/
def advance (w : Nat) (b : Book) : Op → Book
  | .handoff a d => {b with owners := d :: b.owners.erase a}
  | .retain a k => {b with owners := List.replicate k a ++ b.owners}
  | .probe a => if w % 2 = 0 then {b with owners := a :: b.owners} else b
  | .fast a call seen => if w ≠ seen then b else
      {b with owners := b.owners.erase a, winners := if seen = 2 then call :: b.winners else b.winners}
  | .subtract a call => {b with owners := b.owners.erase a, pending := if w = 2 then call :: b.pending else b.pending}
  | .zeroCAS call => {b with pending := b.pending.erase call, winners := if w = 0 then call :: b.winners else b.winners}
  | .shortcut a call => {b with owners := b.owners.erase a, winners := call :: b.winners}
  | .rearm => {b with rearmed := true}
  | .skip => b

def wordAfter (w : Nat) : Op → Nat
  | .retain _ k => (w + 2*k) % modulus
  | .probe _ => (w+2) % modulus
  | .fast _ _ seen => if w ≠ seen then w else if seen = 2 then 1 else (w+modulus-2) % modulus
  | .subtract _ _ => (w+modulus-2) % modulus
  | .zeroCAS _ => if w = 0 then 1 else w
  | .rearm => 2
  | _ => w

/-- Only a live credit can be transferred, duplicated or returned. A zero CAS
    belongs to the invocation whose preceding subtraction observed two. The
    capacity premises are the open-word no-wrap bound for admitted additions. -/
def permits (keyed : Bool) (b : Book) (w : Nat) : Op → Prop
  | .handoff a _ | .fast a _ _ | .subtract a _ => a ∈ b.owners
  | .retain a k => a ∈ b.owners ∧ b.owners.length + k < half
  | .probe _ => keyed = true ∧ b.rearmed = false ∧ (w % 2 = 0 → b.owners.length+1 < half)
  | .zeroCAS call => call ∈ b.pending
  | .shortcut a _ => a ∈ b.owners ∧ keyed = false ∧ w = 2
  | .rearm => w % 2 = 1
  | .skip => True

inductive Good (keyed : Bool) (b : Book) (w : Nat) : Prop where
  | live (noneYet : b.winners = []) (word : w = 2*b.owners.length)
      (fits : b.owners.length < half) (owed : b.owners = [] → b.pending ≠ []) : Good keyed b w
  | retired (once : b.winners.length = 1) (empty : b.owners = [])
      (physical : w % 2 = 1 ∨ ((keyed = false ∨ b.rearmed = true) ∧ w = 2)) : Good keyed b w

theorem erase_one {a : Nat} {xs : List Nat} (mem : a ∈ xs) :
    (xs.erase a).length+1 = xs.length := by
  induction xs with
  | nil => simp at mem
  | cons x xs ih =>
    by_cases eq : x = a
    · subst x; simp [List.erase]
    · have rest : a ∈ xs := by simpa [List.mem_cons,Ne.symm eq] using mem
      simp only [List.erase,show (x == a) = false by simp [eq],List.length_cons]
      have := ih rest; omega

private theorem empty_of_length {xs : List Nat} (h : xs.length = 0) : xs = [] := by
  cases xs <;> simp_all

private theorem still_live {keyed b w} (h : Good keyed b w) (present : b.owners ≠ []) :
    b.winners = [] ∧ w = 2*b.owners.length ∧ b.owners.length < half := by
  cases h with
  | live noneYet word fits _ => exact ⟨noneYet,word,fits⟩
  | retired _ empty _ => contradiction

private theorem has_owner {a : Nat} {xs : List Nat} (mem : a ∈ xs) : xs ≠ [] := by
  intro empty; simp [empty] at mem

theorem start (keyed : Bool) (root) : Good keyed (initial root) 2 :=
  .live rfl rfl (by change 1 < 2^63; decide) (by simp [initial])

theorem preserves {keyed b w a} (h : Good keyed b w) (ok : permits keyed b w a) :
    Good keyed (advance w b a) (wordAfter w a) := by
  cases a with
  | skip => exact h
  | rearm =>
    change w % 2 = 1 at ok
    cases h with
    | live _ word _ _ => omega
    | retired once empty _ => exact .retired once empty (Or.inr ⟨Or.inr rfl,rfl⟩)
  | handoff src dst =>
    have er := erase_one ok
    obtain ⟨z,word,fits⟩ := still_live h (has_owner ok)
    exact .live z (by simpa [advance] using word.trans (congrArg (2*·) er.symm))
      (by simpa [advance,er] using fits) (by simp [advance])
  | retain holder k =>
    obtain ⟨mem,room⟩ := ok
    obtain ⟨z,word,_⟩ := still_live h (has_owner mem)
    refine .live z ?_ ?_ ?_
    · simp [advance,wordAfter,List.length_append,List.length_replicate,word]
      unfold half at room; unfold modulus; omega
    · simpa [advance,Nat.add_comm] using room
    · intro empty
      have len := congrArg List.length empty
      simp [advance] at len
      exact (has_owner mem (empty_of_length (by omega))).elim
  | probe holder =>
    obtain ⟨key,noReset,room⟩ := ok
    cases h with
    | live z word fits owed =>
      have even : w % 2 = 0 := by omega
      have bound := room even
      simp only [advance,even,if_pos,wordAfter]
      refine .live z ?_ ?_ ?_
      · simp only [List.length_cons]; unfold modulus; unfold half at bound; omega
      · exact bound
      · simp
    | retired once empty physical =>
      have odd : w % 2 = 1 := physical.elim id (by simp [key,noReset])
      simp [advance,wordAfter,odd]
      exact .retired once empty (Or.inl (by unfold modulus; omega))
  | fast holder call seen =>
    have er := erase_one ok
    obtain ⟨z,word,fits⟩ := still_live h (has_owner ok)
    by_cases eq : w = seen
    · subst seen
      by_cases last : w = 2
      · apply Good.retired
        · simp [advance,last,z]
        · apply empty_of_length; simp [advance,last]; omega
        · simp [wordAfter,last]
      · apply Good.live
        · simp [advance,last,z]
        · simp [advance,wordAfter,last]; unfold modulus; unfold half at fits; omega
        · simp [advance]; omega
        · intro empty
          have len := congrArg List.length empty
          simp [advance] at len; omega
    · simpa [advance,wordAfter,eq] using h
  | subtract holder call =>
    have er := erase_one ok
    obtain ⟨z,word,fits⟩ := still_live h (has_owner ok)
    refine .live z ?_ ?_ ?_
    · simp [advance,wordAfter]; unfold modulus; unfold half at fits; omega
    · simp [advance]; omega
    · intro empty
      have len := congrArg List.length empty
      simp [advance] at len
      have last : w = 2 := by omega
      simp [advance,last]
  | zeroCAS call =>
    cases h with
    | live z word fits owed =>
      by_cases zero : w = 0
      · exact .retired (by simp [advance,zero,z]) (by apply empty_of_length; change b.owners.length = 0; omega) (by simp [wordAfter,zero])
      · exact .live (by simp [advance,zero,z]) (by simpa [advance,wordAfter,zero] using word)
          fits (by intro empty; simp [advance] at empty; simp [empty] at word; contradiction)
    | retired once empty physical =>
      have nz : w ≠ 0 := by rcases physical with h | ⟨_,h⟩ <;> omega
      exact .retired (by simpa [advance,nz] using once) empty (by simpa [wordAfter,nz] using physical)
  | shortcut holder call =>
    obtain ⟨mem,key,word⟩ := ok
    have er := erase_one mem
    obtain ⟨z,old,_⟩ := still_live h (has_owner mem)
    exact .retired (by simp [advance,z]) (empty_of_length (by simp [advance]; omega)) (Or.inr ⟨Or.inl key,word⟩)

/-- A row is one executed ownership instruction or an application handoff.
    Both the observation and the effect must agree with the physical word. -/
structure Row where
  op : Op
  before : Nat
  deriving DecidableEq

def elected (r : Row) : List Nat := match r.op with
  | .fast _ call seen => if r.before = seen ∧ seen = 2 then [call] else []
  | .zeroCAS call => if r.before = 0 then [call] else []
  | .shortcut _ call => [call]
  | _ => []

def openedDebt (r : Row) : Nat := match r.op with
  | .subtract _ _ => if r.before = 2 then 1 else 0
  | _ => 0

def attempted (r : Row) : Nat := match r.op with | .zeroCAS _ => 1 | _ => 0

def total (f : Row → Nat) : List Row → Nat
  | [] => 0
  | h :: t => f h + total f t

inductive Run (keyed : Bool) : Book → Nat → List Row → Book → Nat → Prop
  | done (b w) : Run keyed b w [] b w
  | step {b w a rs out final} (client : permits keyed b w a)
      (rest : Run keyed (advance w b a) (wordAfter w a) rs out final) :
      Run keyed b w (⟨a,w⟩ :: rs) out final

private theorem count_step (a : Op) (w : Nat) (b : Book) :
    (advance w b a).winners.length = b.winners.length + (elected ⟨a,w⟩).length := by
  cases a <;> simp [advance,elected] <;> try (split <;> simp_all)
  all_goals repeat' (first | split <;> simp_all | (omega; done))

private theorem debt_step {k b w a} (ok : permits k b w a) :
    (advance w b a).pending.length + attempted ⟨a,w⟩ = b.pending.length + openedDebt ⟨a,w⟩ := by
  cases a <;> simp [advance,attempted,openedDebt]
  all_goals first | exact erase_one ok | (split <;> simp_all)

theorem balances {k b w rs out final} (r : Run k b w rs out final) (g : Good k b w) :
    Good k out final ∧ out.winners.length = b.winners.length + total (fun row => (elected row).length) rs ∧
    out.pending.length + total attempted rs = b.pending.length + total openedDebt rs := by
  induction r with
  | done => exact ⟨g,by simp [total],by simp [total]⟩
  | @step b w a rs out final ok _ ih =>
    obtain ⟨endGood,wins,debt⟩ := ih (preserves g ok)
    refine ⟨endGood,?_,?_⟩
    · have step := count_step a w b
      simp only [total]; omega
    · have step := debt_step ok
      simp only [total]; omega

theorem credited_owner {k b w a call} (g : Good k b w) (ok : permits k b w a)
    (winner : call ∈ elected ⟨a,w⟩) :
    (advance w b a).owners = [] ∧ b.winners = [] := by
  have tally := count_step a w b
  have pos : 0 < (elected ⟨a,w⟩).length := by
    cases eq : elected ⟨a,w⟩ with
    | nil => simp [eq] at winner
    | cons => simp
  cases preserves g ok with
  | live z _ _ _ => rw [z] at tally; simp at tally; omega
  | retired once empty _ => exact ⟨empty,empty_of_length (by omega)⟩

/-- A weak credit is private until the acquisition hands it to its caller.
    A fault that prevents that transfer can leave a right outstanding. -/
def untouched (holder : Nat) : Op → Prop
  | .handoff src _ | .fast src _ _ | .subtract src _ | .shortcut src _ => src ≠ holder
  | _ => True

private theorem erase_other {xs : List Nat} {held who} (mem : held ∈ xs) (other : who ≠ held) :
    held ∈ xs.erase who := by
  induction xs with
  | nil => contradiction
  | cons x xs ih =>
    by_cases same : x = who
    · subst x; simpa [List.erase,List.mem_cons,Ne.symm other] using mem
    · simp only [List.erase, show (x == who) = false by simp [same],Bool.false_eq_true,if_false]
      exact (List.mem_cons.mp mem).elim (fun eq => List.mem_cons.mpr (Or.inl eq)) (fun tail => .tail _ (ih tail))

private theorem keep {b held w op} (mem : held ∈ b.owners) (safe : untouched held op) :
    held ∈ (advance w b op).owners := by
  cases op <;> simp [advance] <;> repeat' split
  all_goals first
    | exact mem
    | exact erase_other mem safe
    | exact List.mem_cons.mpr (Or.inr (erase_other mem safe))
    | exact List.mem_cons.mpr (Or.inr mem)
    | exact List.mem_append_of_mem_right _ mem
    | exact Or.inr (erase_other mem safe)
    | exact Or.inr mem

private theorem keeps {k b w rs out v held} (run : Run k b w rs out v) (mem : held ∈ b.owners)
    (safe : ∀ r ∈ rs, untouched held r.op) : held ∈ out.owners := by
  induction run with
  | done => exact mem
  | step _ _ ih => exact ih (keep mem (safe _ (.head _))) (fun r m => safe r (.tail _ m))

theorem stranded {k b w out v held} (pre tail : List Row) (run : Run k b w (pre ++ ⟨.probe held,0⟩::tail) out v)
    (privateRight : ∀ r ∈ tail, untouched held r.op) : held ∈ out.owners := by
  induction pre generalizing b w with
  | nil => cases run with | step _ rest => exact keeps rest (by simp [advance]) privateRight
  | cons r pre ih => cases run with | step _ rest => exact ih rest

/-- Thread 0 retains a second right. It may keep that right or transfer it to
    thread 1 without changing the tracker. After one return, raw word, thread,
    receiver and optional checkout key cannot tell which client history occurred. -/
theorem anonymous_returns :
    let both := advance 2 (initial 0) (.retain 0 1)
    let shared := advance 4 both (.handoff 0 1)
    let first := Op.fast 0 10 4
    let again := Op.shortcut 0 11
    permits false both 4 first ∧ permits false shared 4 first ∧ wordAfter 4 first = 2 ∧
    permits false (advance 4 both first) 2 again ∧
    ¬ permits false (advance 4 shared first) 2 again := by
  simp [permits,initial,advance,wordAfter,List.replicate,List.erase]; decide

end RefTracker.Bridge.CheckoutRights
