import ReadyOrigin

namespace RefTracker.Bridge.MemoryBoundary
open Joint

-- Two subtractors use one cell. The intervening store has no winning parent.
private def actions : Nat → Option Event
  | 0 => some ⟨1,10,103,.rights 0,.add 2 (-2)⟩
  | 1 => some ⟨2,20,201,.rights 0,.write (.word 2)⟩
  | 2 => some ⟨3,30,103,.rights 0,.add 2 (-2)⟩
  | 3 => some ⟨1,10,123,.rights 0,.cas (.word 0) (.word 0) (.word 1) true⟩
  | _ => none

private def x : JMM.Execution :=
  { count := 4, before := fun i j => decide (i < j), program := fun i j => i < j,
    initial := fun _ => .word 2, action := actions, source := fun i => if i = 0 then none else some (i-1) }

private theorem ordered : JMM.Legal x := by
  constructor
  · exact fun _ _ _ _ p => decide_eq_true p
  · simp [x]
  · intro i j k _ _ _ ab bc
    exact decide_eq_true (Nat.lt_trans (of_decide_eq_true ab) (of_decide_eq_true bc))
  · intro i j _ _ ne
    simp only [x,decide_eq_true_eq]; omega
  · intro i e v bound event rd
    change i < 4 at bound
    have ix : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 := by omega
    rcases ix with h | h | h | h <;> subst i <;>
      simp [x,actions] at event <;> subst e <;>
      simp [Access.old] at rd <;> subst v <;>
      simp [x,guard,JMM.Execution.write,actions,Access.written] <;> omega
  · intro i e old a b won bound event eq
    change i < 4 at bound
    have ix : i = 0 ∨ i = 1 ∨ i = 2 ∨ i = 3 := by omega
    rcases ix with h | h | h | h <;> subst i <;>
      simp [x,actions] at event <;> subst e <;> cases eq <;> decide

/-- Volatile/VarHandle order alone admits the old invocation's successful CAS
    after another subtractor exposes zero. This is a countermodel to deriving
    program control flow from JMM.Legal; it is not a Java execution of tryRetire. -/
theorem memory_order_alone : ∃ (exec : JMM.Execution) (cell oldCall newCall : Nat),
    JMM.Legal exec ∧ oldCall ≠ newCall ∧
    exec.action 0 = some ⟨1,oldCall,103,.rights cell,.add 2 (-2)⟩ ∧
    exec.action 1 = some ⟨2,20,201,.rights cell,.write (.word 2)⟩ ∧
    exec.action 2 = some ⟨3,newCall,103,.rights cell,.add 2 (-2)⟩ ∧
    exec.action 3 = some ⟨1,oldCall,123,.rights cell,.cas (.word 0) (.word 0) (.word 1) true⟩ ∧
    exec.before 0 1 ∧ exec.before 1 2 ∧ exec.before 2 3 ∧
    ¬Nonempty (ReadyOrigin.Frame exec cell 20 (JMM.rank exec 1)) := by
  refine ⟨x,0,10,30,ordered,by decide,rfl,rfl,rfl,rfl,rfl,rfl,rfl,?_⟩
  rintro ⟨f⟩
  have earlier : f.site.tick 166 < f.site.tick 201 :=
    (JMM.rank_order ordered (f.site.fits 166) (f.site.fits 201)).mpr
      (ordered.programOrder _ _ (f.site.fits 166) (f.site.fits 201) f.sampleOrder)
  obtain ⟨a,lt,_⟩ := (ReadyOrigin.owed_at_sample ordered f).1
  have one : JMM.rank x 1 = 1 := rfl
  have endAt := f.endTick.trans one
  omega

#print axioms memory_order_alone
end RefTracker.Bridge.MemoryBoundary
