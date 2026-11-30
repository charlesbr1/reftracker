package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.ObjectReference;
import com.sun.jdi.LongValue;
import com.sun.jdi.event.BreakpointEvent;
import com.sun.jdi.event.ClassPrepareEvent;
import com.sun.jdi.event.EventSet;
import com.sun.jdi.event.VMDeathEvent;
import com.sun.jdi.event.VMDisconnectEvent;
import com.sun.jdi.request.EventRequest;
import java.lang.reflect.Field;
import java.util.HashMap;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Exercises the fault boundary separately from the ordinary-interleaving tests. */
public final class ExceptionalPins {
    static final InternalError FAULT = new InternalError("injected probe error");
    static final class Item extends RefTracker {
        int callbacks;
        String closedBy;
        Item() { setCheckoutId("A"); }
        @Override protected void release() {
            callbacks++;
            closedBy = Thread.currentThread().getName();
        }
    }
    static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    static void resumeOld() {}
    static void resumeNew() {}
    static void parked() throws Exception { check(System.in.read() == 1, "missing debugger acknowledgement"); }
    static <T> FutureTask<T> launch(String name, Callable<T> action) {
        var work = new FutureTask<>(action);
        Thread.ofPlatform().daemon().name(name).start(work);
        return work;
    }
    static Field field(Class<?> type, String name) throws Exception {
        var f = type.getDeclaredField(name);
        f.setAccessible(true);
        return f;
    }
    static void fault(Item item, String actor) throws Exception {
        boolean delivered = launch(actor, () -> {
            try { item.acquireReference("A"); }
            catch (InternalError err) { return err == FAULT; }
            return false;
        }).get(15, TimeUnit.SECONDS);
        check(delivered, "preallocated error did not unwind the probe");
    }
    static void child(String scenario) throws Exception {
        var item = new Item();
        var current = field(RefTracker.class, "current");
        var cell = current.get(item);
        var pins = field(cell.getClass(), "pins");
        var rights = field(cell.getClass(), "rights");
        var starts = field(cell.getClass(), "starts");
        long limit = 1L << 62;
        if (scenario.equals("tickets")) {
            starts.setLong(cell, limit - 1);
            var old = launch("old", () -> item.acquireReference("A"));
            parked(); // Passed the preliminary read, immediately before the ticket FAA.
            check(item.acquireReference("A"), "last ticket should be granted");
            resumeOld();
            check(!old.get(15, TimeUnit.SECONDS), "prechecked caller reused the last ticket");
            check(starts.getLong(cell) == limit + 1 && pins.getLong(cell) == Long.MIN_VALUE,
                    "overshoot changed the sealed pin count");
            item.releaseReference();
            item.releaseReference();
            check(item.callbacks == 1 && current.get(item) != cell, "exhausted cell reused");
            System.out.println("Tickets: two concurrent prechecks, one final ticket, one refusal.");
            return;
        }
        if (scenario.equals("single")) {
            fault(item, "fault");
            check(pins.getLong(cell) == 0 && rights.getLong(cell) == 2, "finally did not return the pin");
            System.out.println("Post-increment fault: finally restored pins=0; rights=2.");
            return;
        }
        boolean credit = scenario.equals("credit");
        if (!credit) {
            check(scenario.equals("close"), "unknown scenario");
            check(item.retainOwnedReference(), "second owner A");
        }
        var old = launch("old", () -> {
            if (credit) return item.acquireReference("A");
            item.releaseReference();
            return false;
        });
        parked(); // Old probe before its FAA, or old return before its first CAS.
        if (credit) {
            check(pins.getLong(cell) == 1, "old lookup not pinned");
        } else {
            item.releaseReference();  // 4 -> 2, invalidating the old return's first CAS.
            resumeOld(); parked();    // The old fallback consumed 2 -> 0.
            check(rights.getLong(cell) == 0 && item.acquireReference("A"), "revival");
            check(pins.getLong(cell) == Long.MIN_VALUE, "missing sticky mark");
        }
        // Seed a reachable boundary instead of executing 2^62 calls. One pin
        // belongs to the old probe (credit), or was used for revival (close).
        starts.setLong(cell, limit - 1);
        pins.setLong(cell, credit ? limit - 1 : Long.MIN_VALUE + limit - 2);
        fault(item, "abandon"); // Fail inside the cleanup itself, before its decrement.
        long stranded = pins.getLong(cell);
        check(starts.getLong(cell) == limit && stranded == Long.MIN_VALUE + limit - (credit ? 0 : 1),
                "last ticket failed to seal the cell");
        for (int i = 0; i < 100; i++) check(!item.acquireReference("A"), "exhausted ticket admitted");
        check(pins.getLong(cell) == stranded && starts.getLong(cell) == limit, "exhausted state changed");
        item.releaseReference();
        Object successor = current.get(item);
        check(item.callbacks == 1 && successor != cell, "retirement did not detach A");
        item.setCheckoutId("B");
        if (credit) {
            resumeOld();
            check(!old.get(15, TimeUnit.SECONDS) && rights.getLong(successor) == 2,
                    "stale lookup gained a B right");
            check(rights.getLong(cell) == 3 && item.callbacks == 1 && "B".equals(item.id),
                    "stale FAA should touch only the closed A counter");
            System.out.println("Credit: delayed A lookup refused; B still owns exactly one right.");
        } else {
            check(item.retainOwnedReference(), "second owner B");
            var next = launch("new", () -> { item.releaseReference(); return false; });
            parked();
            item.releaseReference();
            resumeNew(); parked();
            check(rights.getLong(successor) == 0 && "B".equals(item.id), "B not at transient zero");
            resumeOld(); old.get(15, TimeUnit.SECONDS);
            check(item.callbacks == 1 && "B".equals(item.id) && rights.getLong(successor) == 0,
                    "A's delayed return closed B");
            resumeNew(); next.get(15, TimeUnit.SECONDS);
            check(item.callbacks == 2 && "new".equals(item.closedBy), "B's own return must win");
            System.out.println("Close: delayed A return lost; B's own return ran its callback once.");
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length == 2) { child(args[1]); return; }
        String scenario = args[0];
        var connector = Bootstrap.virtualMachineManager().defaultConnector();
        var options = connector.defaultArguments();
        options.get("main").setValue("reftracker.ExceptionalPins child " + scenario);
        options.get("options").setValue("-Xint -cp \"" + System.getProperty("java.class.path") + "\"");
        var vm = connector.launch(options);
        var process = vm.process();
        var parked = new HashMap<String, EventSet>();
        try {
            var requests = vm.eventRequestManager();
            for (String name : new String[]{"reftracker.ExceptionalPins", "reftracker.RefTracker", "reftracker.RefTracker$Cell"}) {
                var request = requests.createClassPrepareRequest();
                request.addClassFilter(name);
                request.setSuspendPolicy(EventRequest.SUSPEND_ALL);
                request.enable();
            }
            boolean finished = false;
            while (!finished) {
                var events = vm.eventQueue().remove(20_000);
                check(events != null, "debugger timed out");
                boolean hold = false;
                for (var event : events) {
                    if (event instanceof ClassPrepareEvent ready) {
                        var type = ready.referenceType();
                        if (type.name().endsWith("$Cell")) {
                            if (scenario.equals("tickets")) {
                                var loc = type.methodsByName("admitProbe").get(0).locationOfCodeIndex(24);
                                var bp = requests.createBreakpointRequest(loc);
                                bp.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                                bp.enable();
                            }
                            continue;
                        }
                        String[] methods = type.name().equals("reftracker.RefTracker")
                                ? new String[]{"acquireById", "acquireById", "acquireById", "tryRetire", "tryRetire"}
                                : new String[]{"resumeOld", "resumeNew"};
                        long[] pcs = methods.length == 5 ? new long[]{41, 68, 161, 44, 84} : new long[]{0, 0};
                        for (int i = 0; i < methods.length; i++) {
                            var loc = type.methodsByName(methods[i]).get(0).locationOfCodeIndex(pcs[i]);
                            var bp = requests.createBreakpointRequest(loc);
                            bp.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                            bp.enable();
                        }
                    } else if (event instanceof BreakpointEvent hit) {
                        String actor = hit.thread().name();
                        long pc = hit.location().codeIndex();
                        String method = hit.location().method().name();
                        if (method.equals("acquireById") && ((actor.equals("fault") && pc == 41) ||
                                (actor.equals("abandon") && pc == 68))) {
                            if (actor.equals("fault")) {
                                var frame = hit.thread().frame(0);
                                var pinned = (ObjectReference) frame.getValue(frame.visibleVariableByName("cell"));
                                var value = (LongValue) pinned.getValue(pinned.referenceType().fieldByName("pins"));
                                check(value.value() == 1, "pin not held at the injection point");
                            }
                            var type = vm.classesByName("reftracker.ExceptionalPins").get(0);
                            hit.thread().stop((ObjectReference) type.getValue(type.fieldByName("FAULT")));
                        } else if (method.equals("resumeOld") || method.equals("resumeNew")) {
                            parked.remove(method.equals("resumeOld") ? "old" : "new").resume();
                        } else if ((actor.equals("old") || actor.equals("new")) &&
                                (pc == 161 || pc == 44 || pc == 84 || method.equals("admitProbe"))) {
                            check(parked.put(actor, events) == null, "actor already parked");
                            hold = true;
                            process.getOutputStream().write(1);
                            process.getOutputStream().flush();
                        }
                    } else if (event instanceof VMDeathEvent || event instanceof VMDisconnectEvent) finished = true;
                }
                if (!finished && !hold) events.resume();
            }
            check(process.waitFor(10, TimeUnit.SECONDS), "child did not exit");
            System.out.write(process.getInputStream().readAllBytes());
            System.err.write(process.getErrorStream().readAllBytes());
            check(process.exitValue() == 0, "scenario failed: " + scenario);
        } finally {
            if (process.isAlive()) process.destroyForcibly();
        }
    }
}
