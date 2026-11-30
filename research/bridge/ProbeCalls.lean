import BudgetProjection

namespace RefTracker.Bridge.ProbeCalls

/-- Dynamic invocation identities distinguish a stranded pin from a later call
    on the same thread. Ticket and pin events carry the receiver's identity
    through the field projection of the enclosing synchronization execution. -/
inductive Action where
  | check (call : Nat) | abandon (call : Nat) | issue (call : Nat)
  | pin (call : Nat) | unpin (call : Nat) | seal | skip

def kind (mine : Nat) : Action → Budget.Kind
  | .check _ => .check
  | .abandon _ => .abandon
  | .issue _ => .ticket
  | .pin i => if i = mine then .ownPin else .otherPin
  | .unpin i => if i = mine then .ownReturn else .otherReturn
  | .seal => .seal
  | .skip => .skip

/-- Lists contain unused tickets and unmatched pins. No thread is required to
    reach its finally. Faulted calls keep their own contribution until detachment. -/
structure Calls where
  issued : Nat
  checked : List Nat
  ready : List Nat
  others : List Nat
  pinned : Bool
  sealed : Bool

def empty : Calls := ⟨0,[],[],[],false,false⟩
def aggregate (b : Calls) : Budget.State :=
  ⟨b.issued,b.checked.length,b.ready.length,⟨b.pinned,b.others.length,b.sealed⟩⟩

def next (mine : Nat) (b : Calls) : Action → Calls
  | .check i => {b with checked := i :: b.checked}
  | .abandon i => {b with checked := b.checked.erase i}
  | .issue i => {b with issued := b.issued+1, checked := b.checked.erase i, ready := if b.issued < Budget.limit then i :: b.ready else b.ready}
  | .pin i => if i = mine then {b with ready := b.ready.erase i, pinned := true}
      else {b with ready := b.ready.erase i, others := i :: b.others}
  | .unpin i => if i = mine then {b with pinned := false} else {b with others := b.others.erase i}
  | .seal => {b with sealed := true}
  | .skip => b

def localStep (mine : Nat) (b : Calls) : Action → Prop
  | .check _ => b.issued < Budget.limit ∧ b.checked.length+1 ≤ Budget.threads
  | .abandon i | .issue i => i ∈ b.checked
  | .pin i => i ∈ b.ready ∧ (i = mine → b.pinned = false)
  | .unpin i => if i = mine then b.pinned = true else i ∈ b.others
  | .seal | .skip => True

private theorem erase_one {i : Nat} {xs : List Nat} (mem : i ∈ xs) :
    (xs.erase i).length+1 = xs.length := by
  induction xs with
  | nil => simp at mem
  | cons x xs ih =>
    by_cases h : x = i
    · subst x; simp [List.erase]
    · have rest : i ∈ xs := by simpa [List.mem_cons,Ne.symm h] using mem
      have diff : (x == i) = false := by simp [h]
      simp only [List.erase,diff,List.length_cons]; have := ih rest; omega

private theorem positive {i : Nat} {xs : List Nat} (mem : i ∈ xs) : 0 < xs.length := by
  have := erase_one mem; omega

theorem legal_step {mine b a} (ok : localStep mine b a) :
    Budget.allowed (kind mine a) (aggregate b) := by
  cases a with
  | check => exact ok
  | abandon | issue => exact positive ok
  | pin i =>
    obtain ⟨mem,free⟩ := ok
    by_cases eq : i = mine
    · simpa [kind,eq,Budget.allowed,aggregate] using And.intro (positive mem) (free eq)
    · simpa [kind,eq,Budget.allowed,aggregate] using positive mem
  | unpin i =>
    by_cases eq : i = mine
    · simpa [kind,eq,Budget.allowed,aggregate] using (show b.pinned = true by simpa [localStep,eq] using ok)
    · have mem : i ∈ b.others := by simpa [localStep,eq] using ok
      simpa [kind,eq,Budget.allowed,aggregate] using positive mem
  | seal | skip => trivial

private theorem length_erase {i : Nat} {xs : List Nat} (mem : i ∈ xs) :
    (xs.erase i).length = xs.length-1 := by have := erase_one mem; omega

theorem commutes {mine b a} (ok : localStep mine b a) :
    aggregate (next mine b a) = Budget.advance (kind mine a) (aggregate b) := by
  cases a with
  | check | seal | skip => rfl
  | abandon i => simp [kind,next,Budget.advance,aggregate,length_erase ok]
  | issue i =>
    by_cases h : b.issued < Budget.limit <;> simp [kind,next,Budget.advance,aggregate,length_erase ok,h]
  | pin i =>
    obtain ⟨mem,_⟩ := ok
    by_cases h : i = mine
    · subst i; simp [kind,next,Budget.advance,aggregate,length_erase mem]
    · simp [kind,next,Budget.advance,aggregate,length_erase mem,h]
  | unpin i =>
    by_cases h : i = mine
    · simp [kind,next,Budget.advance,aggregate,h]
    · have mem : i ∈ b.others := by simpa [localStep,h] using ok
      simp [kind,next,Budget.advance,aggregate,h,length_erase mem]

def book (mine : Nat) (actions : Nat → Action) : Nat → Calls
  | 0 => empty
  | n+1 => next mine (book mine actions n) (actions n)

/-- Construct the aggregate history required by the non-wrap theorem, rather than
    accepting a state for every timestamp. Premises concern individual calls and
    the precheck bound. The same stream defines both states and transitions. -/
def history (mine enter leave : Nat) (actions : Nat → Action)
    (ok : ∀ t, localStep mine (book mine actions t) (actions t))
    (starts : actions enter = .pin mine) (ends : ∀ t, actions t = .unpin mine → t = leave) :
    Budget.History enter leave where
  state := fun t => aggregate (book mine actions t)
  kind := fun t => kind mine (actions t)
  start := rfl
  legal := fun t => legal_step (ok t)
  steps := fun t => commutes (ok t)
  pin := by simp [starts,kind]
  onlyUnpin := by
    intro t h
    apply ends
    cases a : actions t <;> simp [a,kind] at h
    all_goals first | (simp_all; done) | (split at h <;> contradiction)

end RefTracker.Bridge.ProbeCalls
