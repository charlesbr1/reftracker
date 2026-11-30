import Lifted
import OwnedCounter
import Reutilisation
import Synchronization
import ProbeDecoder
import CapturedReceiver

namespace RefTracker.Bridge

open CheckoutKey (Key Fields encode accepts)

def matchQuery (q : Key) (f : Fields) : Option Bool :=
  match q with
  | .text s => matchesJava (some s) 0 f
  | .number n => matchesJava none n f

/-- Compare the returned value of the lifted method with the typed-key model. -/
theorem matching (q : Key) (f : Fields) :
    matchQuery q f = some true ↔ accepts f q := by
  cases q with
  | text s => simp [matchQuery, matchesJava, accepts, eq_comm]
  | number n =>
    unfold matchQuery matchesJava accepts
    split <;> simp_all
    all_goals repeat' split <;> simp_all

theorem matching_total (q : Key) (f : Fields) : matchQuery q f ≠ none := by
  cases q with
  | text s => simp [matchQuery, matchesJava]
  | number n =>
    unfold matchQuery matchesJava
    repeat' split <;> simp_all

theorem checkout_match (q : Key) (live : Option Key) :
    matchQuery q (encode live) = some true ↔ live = some q :=
  (matching q _).trans (CheckoutKey.accepts_iff live q)

open OwnedCounter (S Reach raw watermark maxBatch)

/-- Decode the Java signed comparison after the unsigned shift and the long subtraction. -/
private theorem admission_guard {s : S} (r : Reach s) (k : Nat) (fits : k ≤ maxBatch) :
    ((raw s >>> 1 : Word).toInt ≤
      ((4294967295 : Word) - BitVec.ofInt 64 (Int.ofNat k)).toInt) ↔
    s.rights + k ≤ watermark := by
  have count := OwnedCounter.logical_shift r
  have sign := (OwnedCounter.unsigned_live_word r).2.2
  have kw : (BitVec.ofInt 64 (Int.ofNat k)).toNat = k := by
    change k % 2^64 = k
    apply Nat.mod_eq_of_lt
    dsimp [maxBatch] at fits
    omega
  have sub : ((4294967295 : Word) - BitVec.ofInt 64 (Int.ofNat k)).toNat = 4294967295 - k := by
    rw [BitVec.toNat_sub, kw]
    change (4294967295 + (18446744073709551616 - k)) % 18446744073709551616 = _
    dsimp [maxBatch] at fits
    omega
  rw [BitVec.toInt_eq_toNat_cond, BitVec.toInt_eq_toNat_cond, count, sub]
  dsimp [watermark,maxBatch] at *
  split <;> split <;> omega

theorem negative_refused (n : Int) (neg : n < 0) (cell : Nat) (read : Nat → Word) :
    ownedJava n cell read = some .negative := by
  simp [ownedJava, show ¬ n ≥ 0 by omega]

theorem zero_noop (cell : Nat) (read : Nat → Word) :
    ownedJava 0 cell read = some .noop := by simp [ownedJava]

/-- Covers all nonnegative nonzero Java int arguments and all reachable open counter words.
    The read is at admission time; the eventual atomic update may see a different word. -/
theorem owned_admission {s : S} (r : Reach s) (cell : Nat) (read : Nat → Word)
    (observed : read cell = raw s) (k : Nat) (pos : 0 < k) (fits : k ≤ maxBatch) :
    ownedJava (Int.ofNat k) cell read =
      some (if s.rights+k ≤ watermark then .credit cell (BitVec.ofNat 64 (2*k)) else .refused) := by
  have hk : (k : Int) ≠ 0 := by omega
  have hn : (k : Int) ≥ 0 := by omega
  have mul : (2 : Word) * BitVec.ofInt 64 (Int.ofNat k) = BitVec.ofNat 64 (2*k) := by
    apply BitVec.eq_of_toNat_eq
    change (2 * (k % 2^64)) % 2^64 = (2*k) % 2^64
    rw [Nat.mod_eq_of_lt (show k < 2^64 by dsimp [maxBatch] at fits; omega)]
  unfold ownedJava
  rw [observed, mul]
  simp only [Int.ofNat_eq_coe, hn, hk, true_and, not_false_eq_true, and_false,
    if_false, not_true_eq_false]
  by_cases h : s.rights+k ≤ watermark
  · have yes := (admission_guard r k fits).2 h
    rw [if_pos ⟨hk, yes⟩, if_pos h]
  · have no := mt (admission_guard r k fits).1 h
    rw [if_neg (fun v => no v.2), if_pos ⟨hk, no⟩, if_neg h]

/-- At the later commit, even after interference, the generated FAA credits exactly k rights. -/
theorem delayed_credit {s t : S} (r : Reach s) (later : Reach t) (cell : Nat)
    (read : Nat → Word) (observed : read cell = raw s) (k : Nat) (pos : 0 < k)
    (fits : k ≤ maxBatch) (room : s.rights+k ≤ watermark)
    (pre post : List Nat) (pending : t.pending = pre++k::post) :
    ∃ delta, ownedJava (Int.ofNat k) cell read = some (.credit cell delta) ∧
      (raw t + delta).toNat = 2*(t.rights+k) := by
  exact ⟨_, by rw [owned_admission r cell read observed k pos fits, if_pos room],
    OwnedCounter.physical_owned_add later pre post k pending⟩

end RefTracker.Bridge

namespace RefTracker.Bridge

open CheckoutKey (Key encode)

private abbrev atom := Term.atom
private abbrev op := Term.app
private def cell := atom "@1"
private def refRead := op "read current:Lreftracker/RefTracker$Cell;" [atom "this"]
private def pin (delta : String) := op "faa" [atom "PINS", cell, atom delta]
private def credit := op "faa" [atom "RIGHTS", cell, atom "2"]
private def revalidate := op "matches" [atom "this", atom "text", atom "number"]
private def clearText := op "write id:Ljava/lang/String;" [atom "this", atom "null"]
private def sample := op "read reftracker/RefTracker$Cell.pins:J" [cell]
private def zeroBranch := op "ifeq yes" [op "lcmp" [atom "@166", atom "0"]]
private def rearm := op "set" [atom "RIGHTS", cell, atom "2"]

private def has (p : Path) (pc : Nat) (instruction : Term) := p.contains (pc,instruction)
private def uses (p : Path) (operation handle : String) := p.any fun e =>
  match e.2 with
  | .node (.atom name) (.node (.atom target) _) => name == operation && target == handle
  | _ => false

private def probeChecks (p : Path) :=
  has p 1 refRead && has p 38 (pin "1") && has p 75 refRead &&
  has p 80 (op "if_acmpne no" [atom "@75",cell]) &&
  has p 86 revalidate && has p 89 (op "ifne yes" [atom "@86"]) &&
  has p 161 credit && has p 208 (pin "-1")

private def retireChecks (p : Path) :=
  has p 1 refRead && has p 133 clearText && has p 166 sample &&
  has p 171 zeroBranch && has p 201 rearm

set_option maxRecDepth 16000 in
private theorem extracted_probe :
    probePaths.all (fun p => !uses p "faa" "RIGHTS" || probeChecks p) = true := by decide
set_option maxRecDepth 16000 in
private theorem extracted_retire :
    retirePaths.all (fun p => !uses p "set" "RIGHTS" || retireChecks p) = true := by decide

private def fieldCleared : Key → Nat × Term
  | .text _ => (133, clearText)
  | .number n => if n = 0 then (162, op "write zeroId:Z" [atom "this", atom "0"])
    else (147, op "write numericId:J" [atom "this", atom "0"])

-- One active key is stable until its final return. Exclude branches that would
-- have read zero for an active nonzero key, or an absent flag for an active zero key.
private def consistentRetirement (p : Path) : Key → Bool
  | .text _ => true
  | .number n =>
    let cmp := op "lcmp" [atom "@137",atom "0"]
    if n = 0 then
      !has p 142 (op "ifeq no" [cmp]) && !has p 157 (op "ifeq yes" [atom "@154"])
    else !has p 142 (op "ifeq yes" [cmp])

private def clears (p : Path) (k : Key) := has p (fieldCleared k).1 (fieldCleared k).2

private theorem active_key_clear (k : Key) {p : Path} (reachable : p ∈ retirePaths)
    (inplace : uses p "set" "RIGHTS") (consistent : consistentRetirement p k) :
    clears p k := by
  have scan (q : Key) (cert : retirePaths.all (fun p =>
        !(uses p "set" "RIGHTS" && consistentRetirement p q) || clears p q) = true)
      (ok : consistentRetirement p q) : clears p q := by
    have h := List.all_eq_true.mp cert p reachable
    simpa [inplace, ok] using h
  cases k with
  | text s =>
    exact scan (.text s) (by change retirePaths.all (fun p => !(uses p "set" "RIGHTS" && true) || clears p (.text "")) = true; decide) consistent
  | number n =>
    by_cases z : n = 0
    · subst n; exact scan (.number 0) (by decide) consistent
    · have cert : retirePaths.all (fun p =>
          !(uses p "set" "RIGHTS" && consistentRetirement p (.number 1)) || clears p (.number 1)) = true := by decide
      have c := scan (.number 1) cert (by simpa only [consistentRetirement, if_neg z, if_neg (show (1 : Word) ≠ 0 by decide)] using consistent)
      simpa only [clears,fieldCleared,if_neg z, if_neg (show (1 : Word) ≠ 0 by decide)] using c

private theorem clear_precedes_sample (k : Key) : (fieldCleared k).1 < 166 := by
  cases k with
  | text => exact (by decide : 133 < 166)
  | number n => dsimp only [fieldCleared]; split <;> decide

/-- The call binding names actual synchronization actions, including the field
    read inside matches. Local branches do not need synchronization timestamps. -/
structure Sites (x : JMM.Execution) extends Receiver.Frame (JMM.trace x) where
  index : Nat → Nat
  fits : ∀ pc, index pc < x.count

def Sites.tick {x} (s : Sites x) (pc : Nat) := JMM.rank x (s.index pc)

private theorem Sites.earlier {x} (s : Sites x) (ok : JMM.Legal x) {a b}
    (inCall : x.program (s.index a) (s.index b)) : s.tick a < s.tick b :=
  (JMM.rank_order ok (s.fits a) (s.fits b)).mpr (ok.programOrder _ _ (s.fits a) (s.fits b) inCall)

/-- One physical location suffices for a lookup, including the dedicated numeric-zero flag. -/
def keySlot (item : Nat) : Key → Joint.Loc
  | .text _ => .text item
  | .number n => if n = 0 then .zero item else .number item

def expectedValue : Key → Joint.Value
  | .text s => .text (some s)
  | .number n => if n = 0 then .flag true else .word n

def clearedKeyValue : Key → Joint.Value
  | .text _ => .text none
  | .number n => if n = 0 then .flag false else .word 0

private theorem hiddenValue (q : Key) : clearedKeyValue q ≠ expectedValue q := by
  cases q with
  | text => simp [clearedKeyValue,expectedValue]
  | number n =>
    by_cases z : n = 0
    · simp only [clearedKeyValue,expectedValue,if_pos z]; decide
    · simp only [clearedKeyValue,expectedValue,if_neg z,ne_eq,Joint.Value.word.injEq]
      exact Ne.symm z

def testedValue (q : Key) (v : Joint.Value) : Option Bool :=
  match q,v with
  | .text _, .text text => matchQuery q (Volatile.fields (.text text))
  | .number n,.word bits => if n = 0 then none else matchQuery q (Volatile.fields (.number bits))
  | .number n,.flag b => if n = 0 then matchQuery q (Volatile.fields (.zero b)) else none
  | _,_ => none

theorem tested_value (q : Key) (v : Joint.Value) : testedValue q v = some true ↔ v = expectedValue q := by
  cases q with
  | text s =>
    cases v <;> simp [testedValue,expectedValue,matching,CheckoutKey.accepts,Volatile.fields]
  | number n =>
    cases v <;> by_cases z : n = 0 <;>
      simp only [testedValue,expectedValue,if_pos,if_neg,z,matching,CheckoutKey.accepts,
        Volatile.fields] <;> simp_all
    rw [matching]
    unfold CheckoutKey.accepts
    split <;> simp_all

/-- The id read, id invalidation, zero-pin observation and FAA all refer to one
    execution. Arbitrary intervening operations are allowed, including later pins.
    The local bindings identify instruction invocations and their physical receivers. -/
theorem credit_before_joint_rearm
    {p r : Path} (probe : p ∈ probePaths) (retire : r ∈ retirePaths)
    (adds : uses p "faa" "RIGHTS") (reuses : uses r "set" "RIGHTS")
    (x : JMM.Execution) (legal : JMM.Legal x) (a b : Sites x)
    (q : Key) (consistentKey : consistentRetirement r q) (itemEq : b.item = a.item) (cellEq : b.cell = a.cell)
    (probeOrder : ∀ i j u v, has p i u → has p j v → i < j →
      (i = 38 ∧ j = 86 ∨ i = 161 ∧ j = 208) → x.program (a.index i) (a.index j))
    (retireOrder : ∀ i j u v, has r i u → has r j v → i < j →
      (i = (fieldCleared q).1 ∧ j = 166 ∨ i = 166 ∧ j = 201) → x.program (b.index i) (b.index j))
    (tickets : x.initial (.starts a.cell) = .word 0) (init : x.initial (.pins a.cell) = .word 0)
    (supported : ProbeCalls.Supported x a.cell)
    (calls : ∀ t, ProbeCalls.InvocationRules x a.cell a.call t)
    (start : ProbeCalls.stream x a.cell (a.tick 38) = .pin a.call)
    (stop : ∀ t, ProbeCalls.stream x a.cell t = .unpin a.call → t = a.tick 208)
    (matched : has p 86 revalidate → has p 89 (op "ifne yes" [atom "@86"]) →
      ∃ e v, (JMM.trace x).event (a.tick 86) = some e ∧ e.call = a.call ∧ e.thread = a.thread ∧ e.loc = keySlot a.item q ∧
        e.access = .read v ∧ testedValue q v = some true)
    (hidden : clears r q → ∃ e, (JMM.trace x).event (b.tick (fieldCleared q).1) = some e ∧
      e.call = b.call ∧ e.thread = b.thread ∧ e.loc = keySlot b.item q ∧ e.access = .write (clearedKeyValue q))
    (sampled : has r 166 sample → has r 171 zeroBranch → ∃ e,
      (JMM.trace x).event (b.tick 166) = some e ∧ e.call = b.call ∧ e.thread = b.thread ∧ e.loc = .pins b.cell ∧ e.access = .read (.word 0))
    (faa : has p 161 credit → ∃ e old, Receiver.executes (JMM.trace x) a.toFrame (a.tick 161) 161 credit e ∧
      e.access = .add old 2)
    (reset : has r 201 rearm → ∃ e, Receiver.executes (JMM.trace x) b.toFrame (b.tick 201) 201 rearm e ∧
      e.access = .write (.word 2))
    (fresh : ∀ t, b.tick (fieldCleared q).1 < t → t < a.tick 86 →
      ((JMM.trace x).log (keySlot a.item q)).write t ≠ some (expectedValue q)) :
    a.tick 161 < b.tick 201 ∧
      (∃ w, (JMM.trace x).atTime (a.tick 161) (.rights a.cell) = .word w ∧
        (JMM.trace x).atTime (a.tick 161+1) (.rights a.cell) = .word (w+2)) ∧
      (JMM.trace x).atTime (b.tick 201+1) (.rights a.cell) = .word 2 := by
  let tr := JMM.trace x
  have ok := JMM.consistent legal
  obtain ⟨ledger,rows⟩ := ProbeCalls.reconstruct legal a.cell a.call _ _ (ProbeCalls.stream x a.cell) tickets
    (ProbeCalls.records_of_execution a.cell supported) (fun t => ProbeCalls.discipline_of_invocations (calls t)) start stop
  have hp := List.all_eq_true.mp extracted_probe p probe
  have hr := List.all_eq_true.mp extracted_retire r retire
  simp only [adds, reuses, Bool.not_true, Bool.false_or] at hp hr
  simp only [probeChecks, retireChecks, Bool.and_eq_true] at hp hr
  rcases hp with ⟨⟨⟨⟨⟨⟨⟨_, pinAt⟩, _⟩, _⟩, checkAt⟩, passAt⟩, addAt⟩, outAt⟩
  rcases hr with ⟨⟨⟨⟨_, _⟩, sampleAt⟩, zeroAt⟩, rearmAt⟩
  have clearAt := active_key_clear q retire reuses consistentKey
  obtain ⟨rd,v,rdAt,_,_,rdLoc,rdOp,success⟩ := matched checkAt passAt
  obtain ⟨wr,wrAt,_,_,wrLoc,wrOp⟩ := hidden clearAt
  obtain ⟨sm,smAt,_,_,smLoc,smOp⟩ := sampled sampleAt zeroAt
  rw [itemEq] at wrLoc
  rw [cellEq] at smLoc
  obtain ⟨inc,w,added,incOp⟩ := faa addAt
  obtain ⟨incAt,incLoc⟩ := Receiver.on_saved added (by rfl)
  obtain ⟨res,store,resOp⟩ := reset rearmAt
  obtain ⟨resAt,resLoc⟩ := Receiver.on_saved store (by rfl)
  have pair := Joint.add_result ok incAt incOp
  have storeWord := Joint.update_same resAt
  rw [resOp,resLoc] at storeWord
  refine ⟨?_,⟨w,incLoc ▸ pair⟩,by simpa [cellEq,Joint.Access.written] using storeWord⟩
  have read := Joint.read_value ok rdAt (v:=v) (by simp [rdOp,Joint.Access.old])
  rw [rdLoc,(tested_value _ _).mp success] at read
  have writes : ((JMM.trace x).log (keySlot a.item q)).write (b.tick (fieldCleared q).1) = some (clearedKeyValue q) := by
    simp [Joint.Trace.log,wrAt,wrLoc,wrOp,Joint.Access.written]
  have prior : a.tick 86 < b.tick (fieldCleared q).1 := by
    by_cases before : a.tick 86 < b.tick (fieldCleared q).1
    · exact before
    have distinct : a.tick 86 ≠ b.tick (fieldCleared q).1 := by
      intro eq
      rw [eq,wrAt] at rdAt
      cases Option.some.inj rdAt
      rw [rdOp] at wrOp
      contradiction
    have after : b.tick (fieldCleared q).1 + 1 ≤ a.tick 86 := by omega
    have invisible := Reuse.stable ((JMM.trace x).log (keySlot a.item q)) (· ≠ expectedValue q) after
      (by simpa [Reuse.before,writes] using hiddenValue q)
      (fun t v lo hi w eq => fresh t lo hi (eq ▸ w))
    exact (invisible read).elim
  have p0 := a.earlier legal (probeOrder _ _ _ _ pinAt checkAt (by decide) (by simp))
  have p1 := a.earlier legal (probeOrder _ _ _ _ addAt outAt (by decide) (by simp))
  have r0 := b.earlier legal (retireOrder _ _ _ _ clearAt sampleAt (clear_precedes_sample q) (by simp))
  have r1 := b.earlier legal (retireOrder _ _ _ _ sampleAt rearmAt (by decide) (by simp))
  by_cases before : a.tick 161 < b.tick 201
  · exact before
  · have blocked := Budget.protected_sample ledger tr ok a.cell init rows (t:=b.tick 166) (by omega) (by omega)
    have zero := Joint.read_value ok smAt (v:=.word 0) (by simp [smOp,Joint.Access.old])
    exact (blocked (smLoc ▸ zero)).elim

#print axioms credit_before_joint_rearm

#print axioms checkout_match
#print axioms delayed_credit

end RefTracker.Bridge
