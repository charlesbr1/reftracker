package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.ThreadReference;
import com.sun.jdi.event.*;
import com.sun.jdi.request.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

/** Stops unmodified application bytecode at its actual counter operations. */
public final class RestitutionSuspendue {
    static final class Item extends RefTracker {
        final AtomicInteger returns = new AtomicInteger();
        Item() { id = "A"; }
        @Override protected void release() { returns.incrementAndGet(); }
    }
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    static void witness(String message) { System.out.println("OK " + message); System.out.flush(); }
    static void awaitSignal() throws IOException { check(System.in.read() == '!'); }
    static void armed() { System.out.print(""); }
    static Object field(Object object, Class<?> owner, String name) throws Exception {
        var f = owner.getDeclaredField(name);
        f.setAccessible(true);
        return f.get(object);
    }
    static Object current(Item item) throws Exception { return field(item, RefTracker.class, "current"); }
    static Object value(Object cell, String name) throws Exception { return field(cell, cell.getClass(), name); }
    static boolean marked(Object cell) throws Exception {
        return (long) value(cell, "pins") < 0;
    }
    static void forceFallback(Item item) throws Exception {
        awaitSignal();
        check(item.retainOwnedReference());
        witness("snapshot invalidated by a third right");
        awaitSignal();
        item.releaseReference();
        item.releaseReference();
        witness("one right at the fallback subtraction");
    }
    static void child(boolean firstCas, String scenario) throws Exception {
        boolean beforeMark = scenario.equals("mark");

        var item = new Item();
        Object a = current(item);
        var ready = new CountDownLatch(2);
        var startA = new CountDownLatch(1);
        var startB = new CountDownLatch(1);
        if (firstCas) check(item.retainOwnedReference()); // Owner keeps a separate right for forceFallback().
        var old = new FutureTask<Void>(() -> {
            ready.countDown(); startA.await();
            item.releaseReference("A");
            return null;
        });
        var other = new FutureTask<Void>(() -> {
            ready.countDown(); startB.await();
            if (beforeMark) check(item.acquireReference("A"));
            item.releaseReference();
            return null;
        });
        Thread.ofPlatform().daemon().name("closer-A").start(old);
        Thread.ofPlatform().daemon().name("actor-B").start(other);
        check(ready.await(15, TimeUnit.SECONDS));
        armed(); // Both targets now exist, so all breakpoints can be thread-filtered.
        startA.countDown();
        if (firstCas) forceFallback(item);
        awaitSignal(); // A has already consumed its final right and still owes its zero CAS.
        check((long) value(a,"rights") == 0 && (long) value(a,"pins") == 0 && !marked(a));
        Object b;
        if (beforeMark) {
            b = null;
            witness("A suspended at unmarked zero, with no pin held");
        } else {
            check(item.acquireReference("A") && marked(a));
            item.releaseReference();
            b = current(item);
            check(item.returns.get() == 1 && b != a && value(a, "standby") == null);
            item.id = "B";
            if (firstCas) check(item.retainOwnedReference());
            witness("revived A closed once, detached permanently; B uses another physical cell");
        }
        startB.countDown();
        if (!beforeMark && firstCas) forceFallback(item);
        awaitSignal(); // Both actors now suspended.
        if (beforeMark) {
            check(current(item) == a && (long) value(a, "rights") == 2 && (long) value(a, "pins") == 1);
            check(!marked(a) && item.acquireReference("A"));
            item.releaseReference();
            check(item.returns.get() == 0 && (long) value(a, "rights") == 2);
            witness("weak 0->1 holder suspended before marking; another acquire/drop cannot close A");
        } else {
            check(current(item) == b && (long) value(b, "rights") == 0 && (long) value(b, "pins") == 0);
            witness("B held at a real open zero while A still owes its old CAS");
        }
        old.get(15, TimeUnit.SECONDS); // Debugger resumes only A first.
        if (beforeMark) {
            check(item.returns.get() == 0 && current(item) == a && !marked(a));
            witness("old zero CAS failed before the weak holder could mark");
        } else {
            check(item.returns.get() == 1 && current(item) == b && (long) value(b, "rights") == 0);
            check("B".equals(item.id));
            witness("stale A CAS left both B and its open zero intact");
        }
        other.get(15, TimeUnit.SECONDS);
        int closed = beforeMark ? 1 : 2;
        check(item.returns.get() == closed && current(item) != a && value(a,"standby") == null);
        check(item.id == null && (long) value(current(item),"rights") == 2);
        item.id = "C";
        check(item.acquireReference("C") && !item.acquireReference("A"));
        item.releaseReference();
        item.releaseReference();
        check(item.returns.get() == closed + 1);
        witness("fresh C closes exactly once");
    }
    record Step(String thread, int line) {}
    static int line(List<String> lines, String marker) {
        for (int i=0; i<lines.size(); i++) if (lines.get(i).contains(marker)) return i+1;
        return -1;
    }
    static void ack(BufferedReader out, Process proc) throws Exception {
        long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(15);
        while (!out.ready() && proc.isAlive() && System.nanoTime() < end) Thread.sleep(5);
        check(out.ready());
        String message = out.readLine();
        if (message == null || !message.startsWith("OK ")) throw new AssertionError(message);
        System.out.println(message);
    }
    public static void main(String[] args) throws Exception {
        if (args[0].equals("child")) {
            try { child(Boolean.parseBoolean(args[1]), args[2]); }
            catch (Throwable e) { System.out.println("FAILED " + e); e.printStackTrace(); throw e; }
            return;
        }
        var lines = Files.readAllLines(Path.of(args[0]));
        int first = line(lines, "if (Cell.RIGHTS.compareAndSet(cell, observed,");
        int sub = line(lines, "long previous = (long) Cell.RIGHTS.getAndAdd(cell, -RIGHT)");
        int zero = line(lines, "if (previous != RIGHT || !Cell.RIGHTS.compareAndSet(cell, 0L, CLOSED))");
        int mark = line(lines, "if (previous == 0L)");
        check(sub > 0 && zero > 0 && mark > 0);
        boolean beforeMark = args[1].equals("mark");
        check(beforeMark || args[1].equals("aba"));
        var steps = new ArrayList<Step>();
        if (first > 0) { steps.add(new Step("closer-A",first)); steps.add(new Step("closer-A",sub)); }
        steps.add(new Step("closer-A",zero));
        if (first > 0 && !beforeMark) { steps.add(new Step("actor-B",first)); steps.add(new Step("actor-B",sub)); }
        steps.add(new Step("actor-B",beforeMark ? mark : zero));
        var launcher = Bootstrap.virtualMachineManager().defaultConnector();
        var opts = launcher.defaultArguments();
        opts.get("main").setValue("reftracker.RestitutionSuspendue child " + (first > 0) + " " + args[1]);
        opts.get("options").setValue("-cp \"" + System.getProperty("java.class.path") + "\"");
        var vm = launcher.launch(opts);
        var proc = vm.process();
        try (var out = new BufferedReader(new InputStreamReader(proc.getInputStream()))) {
            var requests = vm.eventRequestManager();
            var prepare = requests.createClassPrepareRequest();
            prepare.addClassFilter("reftracker.RestitutionSuspendue"); prepare.setSuspendPolicy(EventRequest.SUSPEND_ALL); prepare.enable();
            int index = 0;
            ThreadReference held = null;
            var points = new ArrayList<BreakpointRequest>();
            boolean end = false;
            while (!end) {
                var batch = vm.eventQueue().remove(20000);
                check(batch != null);
                for (var event : batch) {
                    if (event instanceof ClassPrepareEvent e) {
                        var arm = requests.createBreakpointRequest(e.referenceType().methodsByName("armed").get(0).location());
                        arm.setSuspendPolicy(EventRequest.SUSPEND_ALL); arm.enable(); prepare.disable();
                    } else if (event instanceof BreakpointEvent e && e.location().method().name().equals("armed")) {
                        var tracker = vm.classesByName("reftracker.RefTracker").get(0);
                        for (var s : steps) {
                            var locations = tracker.locationsOfLine(s.line());
                            check(locations.size() == 1);
                            var request = requests.createBreakpointRequest(locations.get(0));
                            request.addThreadFilter(vm.allThreads().stream().filter(t -> t.name().equals(s.thread())).findFirst().orElseThrow());
                            request.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
                            points.add(request);
                        }
                        points.get(0).enable(); e.request().disable();
                    } else if (event instanceof BreakpointEvent e) {
                        var s = steps.get(index);
                        check(e.thread().name().equals(s.thread()) && e.location().lineNumber() == s.line());
                        e.request().disable();
                        if (s.thread().equals("closer-A") && s.line() == zero) {
                            held = e.thread();
                            held.suspend(); // Persist through EventSet.resume(), allowing actor B to run.
                        }
                        if (++index < steps.size()) points.get(index).enable();
                        proc.getOutputStream().write('!'); proc.getOutputStream().flush(); ack(out, proc);
                        if (index == steps.size()) { check(held != null); held.resume(); ack(out, proc); }
                    } else if (event instanceof VMDeathEvent || event instanceof VMDisconnectEvent) {
                        end = true;
                    }
                }
                if (!end) batch.resume();
            }
            check(index == steps.size() && proc.waitFor(10, TimeUnit.SECONDS) && proc.exitValue() == 0);
            ack(out, proc);
        } finally {
            if (proc.isAlive()) { proc.destroyForcibly(); proc.waitFor(5, TimeUnit.SECONDS); }
            else System.err.write(proc.getErrorStream().readAllBytes());
        }
    }
}
