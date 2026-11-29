import Lean

namespace OwnedCounter

abbrev watermark : Nat := 4294967295
abbrev maxBatch : Nat := 2147483647
abbrev probeCap : Nat := 2147483647

/-- No worker registration. In-flight owned additions carry their individual
    sizes. Each still owns a distinct source right. 'weak' counts only probes
    that may perform a rights FAA after their watermark check. -/
structure S where
  rights : Nat
  weak : Nat
  pending : List Nat

def units : List Nat → Nat
  | [] => 0
  | k::xs => k + units xs

def limit := (watermark-1)*(maxBatch+1) + probeCap

def fits (xs : List Nat) := ∀ k ∈ xs, 0 < k ∧ k ≤ maxBatch

def good (s : S) :=
  s.weak ≤ probeCap ∧ s.pending.length ≤ s.rights ∧ fits s.pending ∧
  s.rights + s.weak + units s.pending ≤ limit

private theorem units_append (a b : List Nat) :
    units (a++b) = units a + units b := by
  induction a with
  | nil => simp [units]
  | cons k xs ih => simp [units,ih,Nat.add_assoc]

private theorem sum_le (xs : List Nat) (bounds : fits xs) :
    units xs ≤ xs.length*maxBatch := by
  induction xs with
  | nil => simp [units]
  | cons k xs ih =>
    have h := (bounds k (.head _)).2
    have rest := ih (fun n mem => bounds n (.tail _ mem))
    simp [units,Nat.add_mul]
    omega

private theorem widen (a b : List Nat) (k n : Nat) (mem : n ∈ a++b) :
    n ∈ a++k::b := by
  induction a with
  | nil => exact .tail _ mem
  | cons h xs ih =>
    cases mem with
    | head => exact .head _
    | tail _ sub => exact .tail _ (ih sub)

private theorem present (a b : List Nat) (k : Nat) : k ∈ a++k::b := by
  induction a with
  | nil => exact .head _
  | cons h xs ih => exact .tail _ ih

/-- 'admit' represents a successful watermark read by an actual owner; every
    live owned FAA fits this case, including the convenience overload for one.
    Subsequent CAS attempts and thread-check stutters change no model element.
    A failed speculative addition on a permanently closed word is treated in
    closed_bias below. Revival on an open zero is a successful weakCommit. -/
inductive Step : S → S → Prop where
  | weakCheck (s) (room : s.weak < probeCap) (small : s.rights < watermark) :
    Step s {s with weak := s.weak+1}
  | weakCommit (s) (inFlight : 0 < s.weak) :
    Step s {s with weak := s.weak-1, rights := s.rights+1}
  | admit (s) (k) (owner : s.pending.length < s.rights) (small : s.rights+k ≤ watermark)
      (pos : 0 < k) (size : k ≤ maxBatch) :
    Step s {s with pending := k::s.pending}
  | commit (s) (pre post : List Nat) (k) (admitted : s.pending = pre++k::post) :
    Step s {s with pending := pre++post, rights := s.rights+k}
  | drop (s) (owner : s.pending.length < s.rights) :
    Step s {s with rights := s.rights-1}
  | unchanged (s) : Step s s

/-- At an admission there are at most R outstanding owned FAA, since the
    caller and every paused owner have distinct rights. At that moment R<W.
    At commit, outstanding potential is only moved into the live rights. -/
theorem preserves {s t} (h : good s) (m : Step s t) : good t := by
  rcases h with ⟨hw,ho,hp,ht⟩
  have sum := sum_le s.pending hp
  cases m with
  | weakCheck room small =>
    exact ⟨by dsimp; omega,ho,hp,by dsimp [limit,watermark,maxBatch,probeCap] at *; omega⟩
  | weakCommit transit =>
    exact ⟨by dsimp; omega,by dsimp; omega,hp,by dsimp; omega⟩
  | admit k owner small pos size =>
    have newFit : fits (k::s.pending) := by
      intro n mem
      rcases List.mem_cons.mp mem with rfl | tail
      · exact ⟨pos,size⟩
      · exact hp n tail
    have newSum := sum_le (k::s.pending) newFit
    refine ⟨hw,by simp; omega,newFit,?_⟩
    dsimp [limit,watermark,maxBatch,probeCap] at *
    omega
  | commit pre post k admitted =>
    have lengths : s.pending.length = pre.length + (post.length+1) := by simp [admitted]
    have total : units s.pending = units pre + (k + units post) := by simp [admitted,units_append,units]
    refine ⟨hw,by simp; omega,?_,?_⟩
    · exact fun n m => hp n (by rw [admitted]; exact widen pre post k n m)
    · dsimp; rw [units_append]; omega
  | drop owner => exact ⟨hw,by dsimp; omega,hp,by dsimp; omega⟩
  | unchanged => exact ⟨hw,ho,hp,ht⟩

inductive Reach : S → Prop where
  | first : Reach ⟨1,0,[]⟩
  | next {s t} : Reach s → Step s t → Reach t

theorem invariant {s} (r : Reach s) : good s := by
  induction r with
  | first => simp [good,fits,units,limit,watermark,maxBatch,probeCap]
  | next _ st ih => exact preserves ih st

def raw (s : S) := BitVec.ofNat 64 (2*s.rights)

theorem unsigned_live_word {s} (r : Reach s) :
    (raw s).toNat = 2*s.rights ∧ 2*s.rights < 2^64 ∧ s.rights < 2^63 := by
  have cap := (invariant r).2.2.2
  dsimp [limit,watermark,maxBatch,probeCap] at cap
  have room : 2*s.rights < 2^64 := by omega
  exact ⟨by simp [raw,BitVec.toNat_ofNat,Nat.mod_eq_of_lt room],room,by omega⟩

/-- The Java unsigned shift decodes even raw words on both sides of the sign bit. -/
theorem logical_shift {s} (r : Reach s) : ((raw s) >>> 1).toNat = s.rights := by
  have val := (unsigned_live_word r).1
  simp [BitVec.toNat_ushiftRight,val,Nat.shiftRight_eq_div_pow]

theorem physical_owned_add {s} (r : Reach s) (a b : List Nat) (k : Nat)
    (admit : s.pending = a++k::b) :
    ((raw s) + BitVec.ofNat 64 (2*k)).toNat = 2*(s.rights + k) := by
  have bounds := (invariant r).2.2.1 k (by rw [admit]; exact present a b k)
  have after := (unsigned_live_word (Reach.next r (Step.commit s a b k admit))).2.1
  have before := (unsigned_live_word r).1
  dsimp at after
  dsimp [maxBatch] at bounds
  simp only [BitVec.toNat_add,BitVec.toNat_ofNat,before]
  rw [Nat.mod_eq_of_lt (show 2*k < 2^64 by omega),Nat.mod_eq_of_lt (show 2*s.rights+2*k < 2^64 by omega)]
  omega

/-- A successful weak FAA on an open cell has the same exact interpretation at
    both signs, even if it commits long after the successful watermark check. -/
theorem physical_weak_add {s} (r : Reach s) (checked : 0 < s.weak) :
    ((raw s) + (BitVec.ofNat 64 2)).toNat = 2*(s.rights+1) := by
  have room := (unsigned_live_word (Reach.next r (Step.weakCommit s checked))).2.1
  dsimp at room
  rw [BitVec.toNat_add,(unsigned_live_word r).1]
  change (2*s.rights + 2) % (2^64) = 2*(s.rights+1)
  rw [Nat.mod_eq_of_lt (by omega)]
  omega

/-- R > 0 is supplied by ownership. Even when a signed Java subtraction
    crosses Long.MIN_VALUE, the resulting raw word is the exact unsigned debit. -/
theorem physical_drop {s} (r : Reach s) (owned : 0 < s.rights) :
    (raw s - (BitVec.ofNat 64 2)).toNat = 2*(s.rights-1) := by
  have room := (unsigned_live_word r).2.1
  rw [BitVec.toNat_sub,(unsigned_live_word r).1]
  change (2*s.rights + (2^64 - 2)) % (2^64) = 2*(s.rights-1)
  have h : 2*s.rights + (2^64-2) = 2*(s.rights-1) + 2^64 := by omega
  rw [h,Nat.add_mod_right,Nat.mod_eq_of_lt (by omega)]

theorem raw_small_matches {s} (r : Reach s) :
    ((raw s).toNat = 0 ↔ s.rights = 0) ∧ ((raw s).toNat = 2 ↔ s.rights = 1) ∧
    (raw s).toNat % 2 = 0 := by
  rw [(unsigned_live_word r).1]
  omega

/-- Late weak FAAs on a detached closed cell preserve oddness and cannot wrap. -/
theorem closed_bias (late : Nat) (bound : late ≤ probeCap) :
    (BitVec.ofNat 64 (1+2*late)).toNat = 1+2*late ∧ (1+2*late)%2 = 1 := by
  dsimp [probeCap] at bound
  exact ⟨by simp [BitVec.toNat_ofNat,Nat.mod_eq_of_lt (show 1+2*late<2^64 by omega)],by omega⟩

theorem suspended_owner_keeps_checkout {s} (r : Reach s) (owns : 0<s.pending.length) :
    0 < s.rights := by
  have h := (invariant r).2.1
  omega

/-- The sign boundary matters. From 2^31 rights, admitting INT_MAX for each of
    2^31 distinct owners before their FAAs really can yield 2^62 live rights. -/
theorem sign_boundary_numbers :
    2^31+maxBatch = watermark ∧ (2^31:Nat)*(maxBatch+1) = 2^62 ∧
    (BitVec.ofNat 64 (2*(2^62))).toInt = -(2^63) ∧
    ((BitVec.ofNat 64 (2*(2^62))) >>> 1).toNat = 2^62 := by decide

abbrev half : Nat := 2147483648

private theorem seedWith (k : Nat) (pos : 0 < k) (fitsK : k ≤ maxBatch)
    (small : 1+k ≤ watermark) : Reach ⟨1+k,0,[]⟩ := by
  have staged := Reach.next Reach.first
    (Step.admit _ k (by decide) small pos fitsK)
  exact Reach.next staged (Step.commit _ [] [] k rfl)

private theorem seed : Reach ⟨half,0,[]⟩ := by
  have h := seedWith maxBatch (by decide) (by omega) (by decide)
  have eq : 1+maxBatch = half := by decide
  rw [eq] at h
  exact h

private theorem stageMany (n : Nat) (room : n ≤ half) :
    Reach ⟨half,0,List.replicate n maxBatch⟩ := by
  induction n with
  | zero => exact seed
  | succ n ih =>
    have can := ih (by omega)
    exact Reach.next can (Step.admit _ maxBatch (by simp; omega)
      (by change half + maxBatch ≤ watermark; decide) (by decide) (by decide))

private theorem commitMany (n m : Nat) (ready : Reach ⟨half + m*maxBatch,0,List.replicate n maxBatch⟩) :
    Reach ⟨half+(m+n)*maxBatch,0,[]⟩ := by
  induction n generalizing m with
  | zero => simpa using ready
  | succ n ih =>
    have paid := Reach.next ready (Step.commit _ [] (List.replicate n maxBatch) maxBatch rfl)
    have ready' : Reach ⟨half+(m+1)*maxBatch,0,List.replicate n maxBatch⟩ := by
      simpa [Nat.add_mul,Nat.add_assoc] using paid
    simpa [Nat.add_comm,Nat.add_left_comm,Nat.add_assoc] using ih (m+1) ready'

/-- Reachability is constructed symbolically. No enormous list or number of
    threads is created at runtime by the tests. -/
theorem sign_boundary_reachable : Reach ⟨2^62,0,[]⟩ := by
  exact commitMany half 0 (stageMany half (by omega))

#print axioms invariant
#print axioms unsigned_live_word
#print axioms logical_shift
#print axioms physical_owned_add
#print axioms physical_weak_add
#print axioms physical_drop
#print axioms raw_small_matches
#print axioms closed_bias
#print axioms suspended_owner_keeps_checkout
#print axioms sign_boundary_numbers
#print axioms sign_boundary_reachable
end OwnedCounter
