import com.sun.management.HotSpotDiagnosticMXBean;
import java.lang.instrument.Instrumentation;
import java.lang.management.ManagementFactory;
import java.util.concurrent.ArrayBlockingQueue;
import reftracker.RefTracker;

/** Standalone shallow-size probe. Run with -javaagent pointing to this class's JAR. */
public final class RefTrackerFootprint {
    private static Instrumentation instrumentation;

    public static void premain(String args, Instrumentation agent) {
        instrumentation = agent;
    }

    private static final class Minimal extends RefTracker {
        @Override protected void release() {}
    }

    private static final class WorkItem extends RefTracker {
        final byte[] bytes = new byte[0];
        final ArrayBlockingQueue<WorkItem> pool = null;
        @Override protected void release() {}
    }

    private static final class Indexed extends RefTracker {
        final int slot = 0;
        @Override protected void release() {}
    }

    // The synthetic superclasses have the same declared field shapes as the
    // RefTracker superclass, with or without its boolean zero marker.
    private static class ShapeWithZero {
        protected volatile String id;
        private volatile long numericId;
        private volatile boolean zeroId;
        private volatile Object current;
    }

    private static class ShapeWithoutZero {
        protected volatile String id;
        private volatile long numericId;
        private volatile Object current;
    }

    private static final class MinimalWithZero extends ShapeWithZero {}
    private static final class MinimalWithoutZero extends ShapeWithoutZero {}

    private static final class WorkItemWithZero extends ShapeWithZero {
        final byte[] bytes = new byte[0];
        final ArrayBlockingQueue<WorkItemWithZero> pool = null;
    }

    private static final class WorkItemWithoutZero extends ShapeWithoutZero {
        final byte[] bytes = new byte[0];
        final ArrayBlockingQueue<WorkItemWithoutZero> pool = null;
    }

    private static final class IndexedWithZero extends ShapeWithZero {
        final int slot = 0;
    }

    private static final class IndexedWithoutZero extends ShapeWithoutZero {
        final int slot = 0;
    }

    private static final class CellWithoutZero {
        private volatile long rights;
        private volatile long pins;
        private volatile Object standby;
        private volatile long starts;
    }

    private static final class CellWithZero {
        private volatile long rights;
        private volatile long pins;
        private volatile Object standby;
        private volatile long starts;
        private volatile boolean zeroId;
    }

    static long size(Object instance) {
        if (instrumentation == null) throw new IllegalStateException("Run with -javaagent:<probe.jar>");
        return instrumentation.getObjectSize(instance);
    }

    private static void tracker(String name, RefTracker real, Object withZero, Object withoutZero,
                                long actualCell, long syntheticCell, long enlargedCell) {
        long realSize = size(real);
        long withSize = size(withZero);
        long withoutSize = size(withoutZero);
        System.out.printf("%s\t%d\t%d\t%d\t%d\t%d\t%d%n", name, realSize, withSize, withoutSize,
                realSize + actualCell, withSize + syntheticCell, withoutSize + enlargedCell);
    }

    static void printVmLayout() {
        System.out.println("java.version=" + System.getProperty("java.version"));
        var vm = ManagementFactory.getPlatformMXBean(HotSpotDiagnosticMXBean.class);
        if (vm != null) {
            for (String name : new String[]{"UseCompactObjectHeaders", "UseCompressedOops", "ObjectAlignmentInBytes"}) {
                try { System.out.println(name + "=" + vm.getVMOption(name).getValue()); }
                catch (IllegalArgumentException ignored) { System.out.println(name + "=unavailable"); }
            }
        }
    }

    public static void main(String[] args) throws Exception {
        printVmLayout();
        var current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        long actualCell = size(current.get(new Minimal()));
        long syntheticCell = size(new CellWithoutZero());
        long enlargedCell = size(new CellWithZero());
        System.out.printf("cell_actual_bytes=%d cell_without_zero_bytes=%d cell_with_zero_bytes=%d%n",
                actualCell, syntheticCell, enlargedCell);
        System.out.println("shape\tactual_outer\tsynthetic_outer_with_zero\tsynthetic_outer_without_zero"
                + "\tactual_outer_plus_cell\tsynthetic_current_outer_plus_cell\tsynthetic_moved_outer_plus_cell");
        tracker("minimal", new Minimal(), new MinimalWithZero(), new MinimalWithoutZero(),
                actualCell, syntheticCell, enlargedCell);
        tracker("payload_and_pool_refs", new WorkItem(), new WorkItemWithZero(), new WorkItemWithoutZero(),
                actualCell, syntheticCell, enlargedCell);
        tracker("slot_int", new Indexed(), new IndexedWithZero(), new IndexedWithoutZero(),
                actualCell, syntheticCell, enlargedCell);
    }
}
