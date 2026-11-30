package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.LongValue;
import com.sun.jdi.ObjectReference;
import com.sun.jdi.ReferenceType;
import com.sun.jdi.event.BreakpointEvent;
import com.sun.jdi.event.ClassPrepareEvent;
import com.sun.jdi.event.EventSet;
import com.sun.jdi.event.VMDeathEvent;
import com.sun.jdi.event.VMDisconnectEvent;
import com.sun.jdi.request.EventRequest;
import com.sun.jdi.request.EventRequestManager;
import java.lang.reflect.Field;
import java.util.HashMap;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Exercises the fault boundary separately from the ordinary-interleaving tests. */
public final class ExceptionalPins {
    private static final int OWNED_CLOSE_CAS = 83;
    private static final int ZERO_CLOSE_CAS = 123;
    static final InternalError FAULT = new InternalError("injected error");
    static final class Item extends RefTracker {
        int callbacks;
        String closedBy;
        Runnable afterRelease;
        Item() { setCheckoutId("A"); }
        @Override protected void release() {
            callbacks++;
            closedBy = Thread.currentThread().getName();
            if (afterRelease != null) afterRelease.run();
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
    private static void breakpoint(EventRequestManager requests, ReferenceType type, String method, int pc) {
        var target = type.methodsByName(method).get(0);
        var location = target.locationOfCodeIndex(pc);
        check(location != null, "missing breakpoint at " + method + ":" + pc);
        if (method.equals("tryRetire")) {
            // A JDI location can point into an operand. Only patch the CAS invocation opcode.
            check(Byte.toUnsignedInt(target.bytecodes()[pc]) == 0xb6,
                    "expected invokevirtual at tryRetire:" + pc);
        }
        var bp = requests.createBreakpointRequest(location);
        bp.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
        bp.enable();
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
        if (scenario.startsWith("borrow-")) {
            boolean publish = scenario.equals("borrow-publish");
            var nextCheckout = new ArrayBlockingQueue<Item>(1);
            launch("borrow", () -> {
                var borrow = RefTracker.tryBorrow(item, "A");
                check(borrow != null, "expected an A right");
                var callbackFailure = new IllegalStateException("after publication");
                if (publish) {
                    item.releaseReference();
                    item.afterRelease = () -> {
                        item.afterRelease = null;
                        item.setCheckoutId("B");
                        nextCheckout.add(item);
                        throw callbackFailure;
                    };
                }
                try {
                    borrow.close();
                    throw new AssertionError("expected the injected error");
                } catch (InternalError e) {
                    check(e == FAULT, "lost the original error");
                    var suppressed = e.getSuppressed();
                    check(publish ? suppressed.length == 1 && suppressed[0] == callbackFailure
                                  : suppressed.length == 0, "unexpected cleanup failure");
                }
                try {
                    var value = borrow.get();
                    throw new AssertionError("get() accepted the interrupted handle: " + value);
                } catch (IllegalStateException closed) { /* expected */ }
                borrow.close();
                check(rights.getLong(cell) == 2 && item.callbacks == (publish ? 1 : 0),
                        "interrupted close spent the wrong number of rights");
                check((publish ? "B" : "A").equals(item.id), "wrong checkout survived");
                return null;
            }).get(15, TimeUnit.SECONDS);
            Item remaining = publish ? nextCheckout.remove() : item;
            check(remaining == item, "unexpected published instance");
            remaining.releaseReference();
            check(item.callbacks == (publish ? 2 : 1), "remaining owner lost its callback");
            System.out.println("Interrupted Borrow.close preserved the surviving " + (publish ? "B" : "A") + " right.");
            return;
        }
        if (scenario.equals("next-key") || scenario.equals("old-key")) {
            boolean next = scenario.equals("next-key");
            var lookup = launch("old", () -> item.acquireReference(next ? "B" : "A"));
            parked(); // The caller captured A's cell but has not read the id yet.
            item.releaseReference();
            item.setCheckoutId("B");
            check(current.get(item) == cell && item.callbacks == 1, "expected in-place reuse");
            resumeOld();
            check(lookup.get(15, TimeUnit.SECONDS) == next, "lookup crossed the id boundary incorrectly");
            item.releaseReference();
            if (next) {
                check(item.callbacks == 1 && "B".equals(item.id), "B lost its lookup right");
                item.releaseReference();
            }
            check(item.callbacks == 2, "expected one callback for each checkout");
            System.out.println("Same cell: delayed lookup for " + (next ? "B acquired B." : "A was refused."));
            return;
        }
        if (scenario.equals("dispatch")) {
            boolean delivered = launch("dispatch", () -> {
                try { item.releaseReference(); }
                catch (InternalError err) { return err == FAULT; }
                return false;
            }).get(15, TimeUnit.SECONDS);
            check(delivered && item.callbacks == 0 && item.id == null && rights.getLong(cell) == 2,
                    "expected retired A, ready word and no dispatch after the injected error");
            System.out.println("Final right consumed; an error before the callback leaves zero dispatches.");
            return;
        }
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
            for (String name : new String[]{"reftracker.ExceptionalPins", "reftracker.RefTracker", "reftracker.RefTracker$Cell", "reftracker.RefTracker$Borrow"}) {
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
                        switch (type.name()) {
                            case "reftracker.RefTracker$Borrow" -> {
                                if (scenario.startsWith("borrow-")) {
                                    var bytes = type.methodsByName("close", "()V").get(0).bytecodes();
                                    check(Byte.toUnsignedInt(bytes[34]) == 0xb5, "expected first field clear");
                                    breakpoint(requests, type, "close", 37);
                                }
                            }
                            case "reftracker.RefTracker$Cell" -> {
                                if (scenario.equals("tickets")) breakpoint(requests, type, "admitProbe", 24);
                            }
                            case "reftracker.RefTracker" -> {
                                switch (scenario) {
                                    case "next-key", "old-key" -> breakpoint(requests, type, "acquireById", 9);
                                    case "dispatch" -> {
                                        var method = type.methodsByName("releaseReference", "()V").get(0);
                                        check(Byte.toUnsignedInt(method.bytecodes()[4]) == 0x99,
                                                "expected ifeq after tryRetire");
                                        var bp = requests.createBreakpointRequest(method.locationOfCodeIndex(4));
                                        bp.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                                        bp.enable();
                                    }
                                    case "single" -> breakpoint(requests, type, "acquireById", 41);
                                    case "credit" -> {
                                        breakpoint(requests, type, "acquireById", 68);
                                        breakpoint(requests, type, "acquireById", 161);
                                    }
                                    case "close" -> {
                                        breakpoint(requests, type, "acquireById", 68);
                                        breakpoint(requests, type, "tryRetire", OWNED_CLOSE_CAS);
                                        breakpoint(requests, type, "tryRetire", ZERO_CLOSE_CAS);
                                    }
                                    case "tickets", "borrow-shared", "borrow-publish" -> { }
                                    default -> throw new AssertionError("unknown scenario: " + scenario);
                                }
                            }
                            case "reftracker.ExceptionalPins" -> {
                                if (!scenario.equals("single") && !scenario.equals("dispatch")) breakpoint(requests, type, "resumeOld", 0);
                                if (scenario.equals("close")) breakpoint(requests, type, "resumeNew", 0);
                            }
                            default -> throw new AssertionError("unexpected class: " + type.name());
                        }
                    } else if (event instanceof BreakpointEvent hit) {
                        String actor = hit.thread().name();
                        long pc = hit.location().codeIndex();
                        String method = hit.location().method().name();
                        if ((method.equals("close") && actor.equals("borrow") && pc == 37)
                                || (method.equals("releaseReference") && actor.equals("dispatch") && pc == 4)
                                || (method.equals("acquireById") && ((actor.equals("fault") && pc == 41)
                                || (actor.equals("abandon") && pc == 68)))) {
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
                                (pc == 9 || pc == 161 || pc == OWNED_CLOSE_CAS || pc == ZERO_CLOSE_CAS ||
                                        method.equals("admitProbe"))) {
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
