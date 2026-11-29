package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.event.*;
import com.sun.jdi.request.*;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Exercise the real gate and VarHandles. The artificial pins represent many paused entrants. */
public final class GateSuspendu {
    private static final long LIMIT = Integer.MAX_VALUE;

    static final class Item extends RefTracker {
        int returns;
        Item() { id = "A"; }
        @Override protected void release() { returns++; }
    }

    static void require(boolean ok) { if (!ok) throw new AssertionError(); }
    static void resumeRejected() {}
    static void resumeEligible() {}

    static void child() throws Exception {
        Item item = new Item();
        Field current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        Object cell = current.get(item);
        Field pins = cell.getClass().getDeclaredField("pins");
        pins.setAccessible(true);
        require(item.acquireReference("A")); // Preallocate spare, leave root as sole owner.
        item.releaseReference();
        for (long marker : new long[]{0, Long.MIN_VALUE}) {
            for (long low : new long[]{LIMIT, Long.MAX_VALUE - 1}) {
                long before = marker | low;
                pins.setLong(cell, before);
                require(!item.acquireReference("A") && pins.getLong(cell) == before);
            }
            pins.setLong(cell, marker | (LIMIT-1));
            require(item.acquireReference("A"));
            item.releaseReference();
            require(pins.getLong(cell) == (marker | (LIMIT-1)));
        }

        pins.setLong(cell, LIMIT-1);
        FutureTask<Boolean> eligible = new FutureTask<>(() -> item.acquireReference("A"));
        FutureTask<Boolean> rejected = new FutureTask<>(() -> item.acquireReference("A"));
        Thread.ofPlatform().daemon().name("gate-eligible").start(eligible);
        require(System.in.read() == 'P' && pins.getLong(cell) == LIMIT);
        Thread.ofPlatform().daemon().name("gate-rejected").start(rejected);
        require(System.in.read() == 'P' && pins.getLong(cell) == LIMIT+1);
        require(!item.acquireReference("A") && pins.getLong(cell) == LIMIT+1);
        resumeRejected();
        require(!rejected.get(10,TimeUnit.SECONDS) && pins.getLong(cell) == LIMIT);
        resumeEligible();
        require(eligible.get(10,TimeUnit.SECONDS) && pins.getLong(cell) == LIMIT-1);
        // Remove only synthetic pins, after both real probes have unpinned.
        pins.setLong(cell,0);
        item.releaseReference();
        require(item.returns == 0);
        item.releaseReference();
        require(item.returns == 1);
        System.out.println("OK pin count gate on marked/unmarked cells, highest legal pin entrants and two overlapping accepted/rejected attempts");
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("child")) { child(); return; }
        var source = Files.readAllLines(Path.of(args[0]));
        int gate = 0;
        for (int i=0; i<source.size(); ++i)
            if (source.get(i).contains("if ((pinsBefore & Long.MAX_VALUE)")) gate=i+1;
        require(gate > 0);
        var launch = Bootstrap.virtualMachineManager().defaultConnector();
        var params = launch.defaultArguments();
        params.get("main").setValue("reftracker.GateSuspendu child");
        params.get("options").setValue("-ea -cp \"" + System.getProperty("java.class.path") + "\"");
        var vm = launch.launch(params);
        var process = vm.process();
        try {
            var requests = vm.eventRequestManager();
            for (String name : List.of("reftracker.GateSuspendu","reftracker.RefTracker")) {
                var prep = requests.createClassPrepareRequest();
                prep.addClassFilter(name); prep.setSuspendPolicy(EventRequest.SUSPEND_ALL); prep.enable();
            }
            EventSet eligible = null, rejected = null;
            boolean end = false;
            int stops=0;
            while (!end) {
                var batch=vm.eventQueue().remove(15_000);
                require(batch!=null);
                boolean parked=false;
                for (var event : batch) {
                    if (event instanceof ClassPrepareEvent prep) {
                        var t=prep.referenceType();
                        var locations = t.name().equals("reftracker.RefTracker") ? List.of(t.locationsOfLine(gate).get(0)) :
                            List.of(t.methodsByName("resumeEligible").get(0).location(),
                                    t.methodsByName("resumeRejected").get(0).location());
                        for (var loc : locations) {
                            var brk=requests.createBreakpointRequest(loc);
                            brk.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD); brk.enable();
                        }
                    } else if (event instanceof BreakpointEvent brk) {
                        String method=brk.location().method().name();
                        if (method.equals("resumeEligible")) { require(eligible!=null); eligible.resume(); }
                        else if (method.equals("resumeRejected")) { require(rejected!=null); rejected.resume(); }
                        else if (brk.thread().name().startsWith("gate-")) {
                            if (brk.thread().name().equals("gate-eligible")) eligible=batch;
                            else rejected=batch;
                            parked=true; stops++;
                            process.getOutputStream().write('P'); process.getOutputStream().flush();
                        }
                    } else if (event instanceof VMDeathEvent || event instanceof VMDisconnectEvent) end=true;
                }
                if (!end && !parked) batch.resume();
            }
            require(process.waitFor(10,TimeUnit.SECONDS));
            System.out.write(process.getInputStream().readAllBytes());
            System.err.write(process.getErrorStream().readAllBytes());
            if (stops!=2 || process.exitValue()!=0) throw new AssertionError("stops="+stops+" exit="+process.exitValue());
        } finally { if (process.isAlive()) process.destroyForcibly(); }
    }
}
