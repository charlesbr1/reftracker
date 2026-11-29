package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.VirtualMachine;
import com.sun.jdi.event.*;
import com.sun.jdi.request.EventRequest;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Two real bulk admissions held after a successful precheck, before their FAA. */
public final class BulkSuspendu {
    static void require(boolean ok) { if (!ok) throw new AssertionError(); }
    static void commit() { System.out.print(""); }

    static void child() throws Exception {

        var item = new VerifierDirect.Frame();
        int k = VerifierDirect.MAX_ADDITIONAL;
        long floor = VerifierDirect.WATERMARK - k;
        require(item.retainOwnedReferences(k));
        require(item.retainOwnedReferences(Math.toIntExact(floor - k - 1)));
        require(VerifierDirect.word(item) == 2 * floor);
        // The caller transfers one of its existing rights to each incoming worker.
        var a = new FutureTask<>(() -> item.retainOwnedReferences(k));
        var b = new FutureTask<>(() -> item.retainOwnedReferences(k));
        Thread.ofPlatform().daemon().name("bulk-A").start(a);
        Thread.ofPlatform().daemon().name("bulk-B").start(b);
        require(System.in.read() == 'P' && System.in.read() == 'P');
        require(VerifierDirect.word(item) == 2 * floor && item.returns.get() == 0);
        commit();
        require(a.get(10,TimeUnit.SECONDS) && b.get(10,TimeUnit.SECONDS));
        long finalWord = 2 * (VerifierDirect.WATERMARK + k);
        require(VerifierDirect.word(item) == finalWord && finalWord > 2L * VerifierDirect.WATERMARK);
        require(!item.retainOwnedReferences(1) && !item.retainOwnedReference());
        require(VerifierDirect.word(item) == finalWord && item.returns.get() == 0);
        System.out.println("OK two admitted FAA calls commit across watermark; exact final raw word " + finalWord);
    }

    static void check(Path src) throws Exception {
        var lines = Files.readAllLines(src);
        int line = -1;
        for (int i=0; i<lines.size(); i++)
            if (lines.get(i).contains("Cell.RIGHTS.getAndAdd(cell, RIGHT * additional)")) line = i+1;
        require(line > 0);
        var launcher = Bootstrap.virtualMachineManager().defaultConnector();
        var opts = launcher.defaultArguments();
        opts.get("main").setValue("reftracker.BulkSuspendu child");
        opts.get("options").setValue("-cp \"" + System.getProperty("java.class.path") + "\"");
        VirtualMachine vm = launcher.launch(opts);
        var child = vm.process();
        try {
            var requests = vm.eventRequestManager();
            for (String name : new String[]{"reftracker.RefTracker", "reftracker.BulkSuspendu"}) {
                var prep = requests.createClassPrepareRequest();
                prep.addClassFilter(name); prep.setSuspendPolicy(EventRequest.SUSPEND_ALL); prep.enable();
            }
            var parked = new ArrayList<EventSet>();
            boolean end = false;
            while (!end) {
                EventSet batch = vm.eventQueue().remove(15_000);
                require(batch != null);
                boolean keep = false;
                for (var event : batch) {
                    if (event instanceof ClassPrepareEvent e) {
                        var type = e.referenceType();
                        var loc = type.name().equals("reftracker.RefTracker") ? type.locationsOfLine(line).get(0)
                                : type.methodsByName("commit").get(0).location();
                        var brk = requests.createBreakpointRequest(loc);
                        brk.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD); brk.enable();
                    } else if (event instanceof BreakpointEvent e) {
                        if (e.location().method().name().equals("commit")) {
                            require(parked.size() == 2);
                            for (var held : parked) held.resume();
                        } else if (e.thread().name().startsWith("bulk-")) {
                            parked.add(batch);
                            keep = true;
                            child.getOutputStream().write('P'); child.getOutputStream().flush();
                        }
                    } else if (event instanceof VMDeathEvent || event instanceof VMDisconnectEvent) {
                        end = true;
                    }
                }
                if (!keep && !end) batch.resume();
            }
            require(parked.size() == 2 && child.waitFor(10,TimeUnit.SECONDS));
            System.out.write(child.getInputStream().readAllBytes());
            System.err.write(child.getErrorStream().readAllBytes());
            require(child.exitValue() == 0);
        } finally {
            if (child.isAlive()) child.destroyForcibly();
        }
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("child")) child(); else check(Path.of(args[0]));
    }
}
