import Contracts
import Retirement

namespace RefTracker.Bridge

/-- A normally winning compiled return uses a CAS on its captured cell. Match
    the CAS event to the shared heap and the pending invocation in that cell's
    lifecycle. Either election spends the generation held at capture. -/
theorem closing_origin {p : Path} (path : p ∈ retirePaths) (won : Contracts.wins p)
    {tr : Joint.Trace} (ok : Joint.Consistent tr) (cell origin : Nat)
    (tick : Nat → Nat) (state : Nat → Retirement.State)
    (pending : ∀ pc, Contracts.site p pc = true → Retirement.Pending origin (state (tick pc)))
    (binding : ∀ pc, Contracts.site p pc = true → ∃ e observed,
      tr.event (tick pc) = some e ∧ e.loc = .rights cell ∧ e.access =
        .cas observed (.word (if pc = 44 then 2 else 0)) (.word 1) true) :
    ∃ pc, (pc = 44 ∨ pc = 84) ∧ origin = (state (tick pc)).generation ∧
      tr.atTime (tick pc) (.rights cell) = .word (if pc = 44 then 2 else 0) ∧
      tr.atTime (tick pc + 1) (.rights cell) = .word 1 := by
  have finish (pc) (wins : Contracts.site p pc = true) :
      origin = (state (tick pc)).generation ∧
      tr.atTime (tick pc) (.rights cell) = .word (if pc = 44 then 2 else 0) ∧
      tr.atTime (tick pc + 1) (.rights cell) = .word 1 := by
    obtain ⟨e,v,evt,loc,act⟩ := binding pc wins
    have result := Joint.cas_result ok evt act
    rw [loc] at result
    exact ⟨Retirement.pending_origin (pending pc wins),result.1.mp rfl,result.2⟩
  rcases Contracts.winning_site path won with w | w
  · exact ⟨44,Or.inl rfl,finish 44 w⟩
  · exact ⟨84,Or.inr rfl,finish 84 w⟩

#print axioms closing_origin
end RefTracker.Bridge
