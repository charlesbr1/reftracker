package bench;
import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;

@OutputTimeUnit(TimeUnit.SECONDS)
@BenchmarkMode(Mode.Throughput)
public class ParId {
    private static final String ID = "capture-en-cours";
    private static final String QUERY = new String(ID);

    static final class NewFrame extends candidate.RefTracker {
        int returns;
        int value;
        NewFrame() { value=37; id=ID; }
        @Override protected void release() { returns++; }
    }
    static final class PriorFrame extends precedent.RefTracker {
        int returns;
        int value;
        PriorFrame(Domain d) { super(d); value=37; id=ID; }
        @Override protected void release() { returns++; }
    }
    static final class OldFrame extends mail.RefTracker {
        int returns;
        int value;
        OldFrame() { value=37; id=ID; }
        @Override protected void release() { returns++; }
    }
    @State(Scope.Benchmark)
    public static class Shared {
        @Param({"SANS_WORKER","AVEC_WORKER","MAIL_2017"}) public String mode;
        final precedent.RefTracker.Domain domain = new precedent.RefTracker.Domain(3);
        final NewFrame current = new NewFrame();
        final PriorFrame prior = new PriorFrame(domain);
        final OldFrame original = new OldFrame();
        @TearDown public void verify() {
            // A root is kept for the entire trial. All measured calls must balance.
            current.releaseReference();
            prior.releaseReference();
            original.releaseReference();
            if (current.returns!=1 || prior.returns!=1 || original.returns!=1)
                throw new AssertionError("Unbalanced rights");
        }
    }
    @State(Scope.Thread)
    public static class Reader {
        precedent.RefTracker.Worker worker;
        @Setup public void setup(Shared s) {
            if (s.mode.equals("AVEC_WORKER")) worker = s.domain.register();
        }
        @TearDown public void end() { if (worker != null) worker.close(); }
    }

    @Benchmark public int acquireReadRelease(Shared s, Reader r) {
        return switch (s.mode) {
            case "SANS_WORKER" -> {
                if (!s.current.acquireReference(QUERY)) throw new AssertionError();
                try { yield s.current.value; } finally { s.current.releaseReference(); }
            }
            case "AVEC_WORKER" -> {
                if (!s.prior.acquireReference(r.worker,QUERY)) throw new AssertionError();
                try { yield s.prior.value; } finally { s.prior.releaseReference(); }
            }
            case "MAIL_2017" -> {
                if (!s.original.acquireReference(QUERY)) throw new AssertionError();
                try { yield s.original.value; } finally { s.original.releaseReference(); }
            }
            default -> throw new AssertionError();
        };
    }
}
