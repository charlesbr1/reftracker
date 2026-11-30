import ReturnMemory

namespace RefTracker.Bridge.RearmReturns
open CheckoutRights

/-- A qualifying lookup from raw zero is the only way to create a new holder
    while an earlier return still owes its zero CAS. Direct handoff has none. -/
def noRevival (r : Row) : Prop := match r.op with
  | .probe _ => r.before ≠ 0
  | _ => True

private def debtAt (b : Book) (w : Nat) := b.pending.length = (if w = 0 then 1 else 0)

private theorem nonempty {b w k owner} (g : Good k b w) (owns : owner ∈ b.owners) :
    0 < b.owners.length ∧ w = 2*b.owners.length ∧ b.owners.length < half := by
  cases g with
  | live _ count fits _ =>
    refine ⟨?_,count,fits⟩
    cases eq : b.owners <;> simp_all
  | retired _ empty _ => simp [empty] at owns

private theorem step {k b w a} (g : Good k b w) (ok : permits k b w a)
    (fresh : noRevival ⟨a,w⟩) (before : debtAt b w) :
    debtAt (advance w b a) (wordAfter w a) := by
  unfold debtAt at before ⊢
  cases a with
  | skip | handoff => exact before
  | retain owner n =>
    obtain ⟨mem,room⟩ := ok
    obtain ⟨pos,word,_⟩ := nonempty g mem
    have nz : w ≠ 0 := by omega
    have later : (w+2*n)%modulus ≠ 0 := by unfold half at room; unfold modulus; omega
    simpa [advance,wordAfter,later,nz] using before
  | probe owner =>
    have nz : w ≠ 0 := fresh
    have nextNonZero : (w+2)%modulus ≠ 0 := by
      cases g with
      | live _ count _ _ =>
        have room := ok.2.2 (by omega)
        unfold half at room; unfold modulus; omega
      | retired _ _ physical => rcases physical with odd | ⟨_,two⟩ <;> unfold modulus <;> omega
    by_cases even : w%2 = 0 <;> simpa [advance,wordAfter,nz,even,nextNonZero] using before
  | fast owner id snap =>
    obtain ⟨pos,word,fits⟩ := nonempty g ok
    have nz : w ≠ 0 := by omega
    by_cases hit : w = snap
    · subst snap; by_cases one : w = 2
      · simpa [advance,wordAfter,one,nz] using before
      · have nonzero : (w+modulus-2)%modulus ≠ 0 := by unfold modulus; unfold half at fits; omega
        simpa [advance,wordAfter,one,nz,nonzero] using before
    · simpa [advance,wordAfter,hit] using before
  | subtract owner call =>
    obtain ⟨pos,word,fits⟩ := nonempty g ok
    have nz : w ≠ 0 := by omega
    have wrap : (w+modulus-2)%modulus = 0 ↔ w = 2 := by unfold modulus; unfold half at fits; omega
    by_cases one : w = 2
    · have zero := wrap.mpr one
      simp [nz] at before
      simp only [advance,wordAfter,zero,one,if_pos,List.length_cons,before]; decide
    · simpa [advance,wordAfter,one,wrap,nz] using before
  | zeroCAS call =>
    have mem : call ∈ b.pending := ok
    have er := CheckoutRights.erase_one mem
    by_cases zero : w = 0 <;> simp [advance,wordAfter,zero] at before ⊢ <;> omega
  | shortcut owner id =>
    obtain ⟨_,_,one⟩ := ok
    simpa [advance,wordAfter,one] using before
  | rearm =>
    have odd : w%2 = 1 := ok
    have nz : w ≠ 0 := by omega
    simpa [advance,wordAfter,nz] using before

/-- No outstanding zero-CAS invocation crosses a handback without a zero
    revival. This applies to every prefix, even if earlier calls are suspended. -/
theorem pending_at_handback {k root rs out w} (run : Run k (initial root) 2 rs out w)
    (clean : ∀ r ∈ rs, noRevival r) :
    out.pending.length = (if w = 0 then 1 else 0) := by
  have aux {b v rs out w} (r : Run k b v rs out w) (good : Good k b v) (debt : debtAt b v)
      (ok : ∀ row ∈ rs, noRevival row) : debtAt out w := by
    induction r with
    | done => exact debt
    | @step _ _ _ _ _ _ permit _ ih =>
      exact ih (preserves good permit) (step good permit (ok _ (.head _)) debt) (fun e m => ok e (.tail _ m))
  exact aux run (start _ _) (by simp [debtAt,initial]) clean

private theorem direct {b w rs out v} (r : Run false b w rs out v) : ∀ row ∈ rs, noRevival row := by
  induction r with
  | done => simp
  | @step b w a _ _ _ ok _ ih =>
    intro row mem
    rcases List.mem_cons.mp mem with head | tail
    · subst row; cases a <;> simp_all [noRevival,permits]
    · exact ih row tail

/-- At the callback of an unkeyed checkout, suspended Java calls have neither
    a spendable right nor a still-unattempted zero CAS. Reuse does not have to
    wait for the stacks of earlier returns to unwind. -/
theorem direct_handback {x : JMM.Execution} (legal : JMM.Legal x) (cell t root : Nat)
    (es : List CallbackPrefix.Event) (word : (JMM.trace x).atTime t (.rights cell) = .word 2)
    (record : ReturnMemory.Recorded (JMM.trace x) cell t (CallbackPrefix.physical es))
    (client : PendingReturns.Client false (initial root) (CallbackPrefix.physical es))
    (calls : CallbackPrefix.Running es) (callback : 0 < CallbackPrefix.count es) :
    let b := ReturnMemory.finalBook (initial root) (CallbackPrefix.physical es)
    b.owners = [] ∧ b.pending = [] := by
  have permits := PendingReturns.actual_fallbacks (CallbackPrefix.pieces calls) client
  obtain ⟨w,run⟩ := ReturnMemory.accounted legal false cell _ t _ 2 (by decide) word record permits
  obtain ⟨good,tally,_⟩ := balances run (start _ _)
  have debt := pending_at_handback run (direct run)
  have bound := CallbackPrefix.no_extra_callbacks calls
  unfold CallbackPrefix.weight at bound
  change (ReturnMemory.finalBook (initial root) (CallbackPrefix.physical es)).winners.length = 0 + _ at tally
  rw [Nat.zero_add] at tally
  cases good with
  | live none _ _ _ => rw [none] at tally; simp at tally; omega
  | retired _ empty physical =>
    have nz : w ≠ 0 := by rcases physical with odd | ⟨_,two⟩ <;> omega
    simp [nz] at debt
    have nilOfLength {xs : List Nat} (zero : xs.length = 0) : xs = [] := by
      cases xs with
      | nil => rfl
      | cons _ _ => simp only [List.length_cons] at zero
    exact ⟨empty,nilOfLength debt⟩

#print axioms direct_handback
end RefTracker.Bridge.RearmReturns
