package reftracker;

import com.sun.jdi.*;
import com.sun.jdi.connect.*;
import com.sun.jdi.event.*;
import com.sun.jdi.request.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

public class VerificationPauses {
    private static final int PAUSED_CALLS = 3;
    private static final class Item extends RefTracker {
        int callbacks;
        
        void checkout(String next) { id = next; }
        protected void release() { callbacks++; }
    }
    static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }
    static void resumeWorkers() { System.out.println("Reprise des threads suspendus."); }
    static void scenario(String mode, boolean numeric) throws Exception {

        Item t = new Item();
        Thread[] workers = new Thread[PAUSED_CALLS];
        AtomicBoolean wrong = new AtomicBoolean();
        for (int i = 0; i < workers.length; i++) {
            String identity = "ancienne-" + i;
            long numericId = i - 1L;
            if (numeric) t.setCheckoutId(numericId);
            else t.checkout(identity);
            workers[i] = new Thread(() -> {
                if (numeric ? t.acquireReference(numericId) : t.acquireReference(identity)) {
                    wrong.set(true);
                }
            }, "pause-" + i);
            workers[i].start();
            check(System.in.read() == 'P');
            if (numeric) t.releaseReference(numericId);
            else t.releaseReference(identity);
            check(t.callbacks == i + 1);
        }
        // All delayed operations remain parked through 100 more checkouts.
        for (int i = 0; i < 100; i++) {
            String identity = "tournant-" + i;
            if (i % 2 == 0) {
                t.setCheckoutId(1000L + i);
                check(t.acquireReference(1000L + i));
            } else {
                t.checkout(identity);
                check(t.acquireReference(identity));
            }
            t.releaseReference();
            t.releaseReference();
            check(t.callbacks == workers.length + i + 1);
        }
        t.checkout("active");
        resumeWorkers();
        for (Thread w : workers) w.join();
        check(!wrong.get() && t.callbacks == workers.length + 100);
        check(t.acquireReference("active"));
        t.releaseReference("active");
        check(t.callbacks == workers.length + 100);
        t.releaseReference();
        check(t.callbacks == workers.length + 101);
        System.out.println((numeric ? "long " : "String ") + mode + " : trois appels retardés, 100 recyclages, droits intacts.");
    }
    static int sourceLine(Path source, String pattern) throws Exception {
        List<String> lines = Files.readAllLines(source);
        boolean inAcquisition = false;
        for (int i = 0; i < lines.size(); i++) {
            String line = lines.get(i);
            if (line.startsWith("    private boolean acquireById(")) inAcquisition = true;
            if (inAcquisition && line.contains(pattern)) return i + 1;
            if (inAcquisition && line.equals("    }")) break;
        }
        throw new IllegalArgumentException(pattern);
    }
    static void breakpoint(VirtualMachine vm, Location loc) {
        BreakpointRequest req = vm.eventRequestManager().createBreakpointRequest(loc);
        req.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD);
        req.enable();
    }
    static void run(Path source, String mode, boolean numeric) throws Exception {
        String marker;
        switch (mode) {
            case "avant-protection": marker = "cell.ensureStandby()"; break;
            case "apres-pin": marker = "if ((pinsBefore & Long.MAX_VALUE)"; break;
            case "apres-validation": marker = "Cell.RIGHTS.getAndAdd(cell, RIGHT)"; break;
            default: throw new IllegalArgumentException(mode);
        }
        int line = sourceLine(source, marker);
        LaunchingConnector launch = Bootstrap.virtualMachineManager().defaultConnector();
        Map<String, Connector.Argument> args = launch.defaultArguments();
        args.get("main").setValue("reftracker.VerificationPauses enfant " + mode + " " + numeric);
        args.get("options").setValue("--add-modules jdk.jdi -cp \"" + System.getProperty("java.class.path") + "\"");
        VirtualMachine vm = launch.launch(args);
        Process child = vm.process();
        try {
            for (String name : new String[]{"reftracker.RefTracker", "reftracker.VerificationPauses"}) {
                ClassPrepareRequest req = vm.eventRequestManager().createClassPrepareRequest();
                req.addClassFilter(name);
                req.setSuspendPolicy(EventRequest.SUSPEND_ALL);
                req.enable();
            }
            List<EventSet> held = new ArrayList<>();
            boolean done = false;
            while (!done) {
                EventSet batch = vm.eventQueue().remove(10000);
                if (batch == null) throw new AssertionError("Point d'arrêt non atteint");
                boolean park = false;
                for (Event e : batch) {
                    if (e instanceof VMDeathEvent || e instanceof VMDisconnectEvent) {
                        done = true;
                    } else if (e instanceof ClassPrepareEvent ce) {
                        ReferenceType type = ce.referenceType();
                        Location loc = type.name().equals("reftracker.RefTracker")
                                ? type.locationsOfLine(line).get(0)
                                : type.methodsByName("resumeWorkers").get(0).location();
                        breakpoint(vm, loc);
                    } else if (e instanceof BreakpointEvent bp) {
                        if (bp.location().method().name().equals("resumeWorkers")) {
                            check(held.size() == PAUSED_CALLS);
                            for (EventSet pending : held) pending.resume();
                        } else if (bp.thread().name().startsWith("pause-")) {
                            held.add(batch);
                            park = true;
                            child.getOutputStream().write('P');
                            child.getOutputStream().flush();
                        }
                    }
                }
                if (!park && !done) batch.resume();
            }
            check(child.waitFor(10, TimeUnit.SECONDS));
            System.out.write(child.getInputStream().readAllBytes());
            System.err.write(child.getErrorStream().readAllBytes());
            check(child.exitValue() == 0);
        } finally {
            if (child.isAlive()) child.destroyForcibly();
        }
    }
    public static void main(String[] args) throws Exception {
        if (args.length == 3 && args[0].equals("enfant")) {
            scenario(args[1], Boolean.parseBoolean(args[2]));
            return;
        }
        Path source = Path.of(args.length == 0 ? "RefTracker.java" : args[0]);
        for (String mode : new String[]{"avant-protection", "apres-pin", "apres-validation"}) {
            run(source, mode, false);
            run(source, mode, true);
        }
    }
}
