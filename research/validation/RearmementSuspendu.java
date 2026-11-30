package reftracker;

import com.sun.jdi.Bootstrap;
import com.sun.jdi.event.*;
import com.sun.jdi.request.*;
import java.lang.reflect.Field;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** A late pin may exist at the reset even if the zero-pin snapshot was exact. */
public final class RearmementSuspendu {
    static final class Item extends RefTracker {
        int returns;
        Item() { id = "A"; }
        @Override protected void release() { returns++; }
    }
    static void require(boolean ok) { if (!ok) throw new AssertionError(); }
    static void republished() {}
    static void child() throws Exception {
        var item = new Item();
        Field current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        Object cell = current.get(item);
        Field pins = cell.getClass().getDeclaredField("pins");
        pins.setAccessible(true);
        var weak = new FutureTask<>(() -> item.acquireReference("A"));
        var closer = new FutureTask<Void>(() -> { item.releaseReference(); return null; });
        Thread.ofPlatform().daemon().name("stale-A").start(weak);
        require(System.in.read() == 'P');
        Thread.ofPlatform().daemon().name("closer-A").start(closer);
        closer.get(10,TimeUnit.SECONDS);
        require(item.returns==1 && pins.getLong(cell)==1 && current.get(item)==cell && item.id==null);
        // The old probe remains pinned to this physical cell while a complete
        // checkout without a key starts and ends on the same pooled instance.
        require(!item.acquireReference("A") && !item.acquireReference(0L));
        item.releaseReference();
        require(item.returns==2 && item.id==null && pins.getLong(cell)==1);
        item.id="B";
        republished();
        require(!weak.get(10,TimeUnit.SECONDS) && pins.getLong(cell)==0);
        require(item.acquireReference("B"));
        item.releaseReference();
        require(item.returns==2);
        item.releaseReference();
        require(item.returns==3);
        System.out.println("OK late stale pin survives an entire keyless checkout and rejects after republication");
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("child")) { child(); return; }
        var lines=Files.readAllLines(Path.of(args[0]));
        int before=0,after=0,rearm=0;
        for(int i=0;i<lines.size();i++) {
            String s=lines.get(i);
            if (s.contains("Cell.PINS.getAndAdd(cell, 1L)")) before=i+1;
            if (s.contains("if ((cell.pins & Long.MAX_VALUE)")) after=i+1;
            if (s.contains("Cell.RIGHTS.setVolatile(cell, RIGHT)")) rearm=i+1;
        }
        require(before>0 && after>0 && rearm>0);
        var launch=Bootstrap.virtualMachineManager().defaultConnector();
        var opts=launch.defaultArguments();
        opts.get("main").setValue("reftracker.RearmementSuspendu child");
        opts.get("options").setValue("-cp \"" + System.getProperty("java.class.path") + "\"");
        var vm=launch.launch(opts);
        var proc=vm.process();
        try {
            var requests=vm.eventRequestManager();
            for(String cls:new String[]{"reftracker.RefTracker","reftracker.RearmementSuspendu"}) {
                var prepare=requests.createClassPrepareRequest();
                prepare.addClassFilter(cls); prepare.setSuspendPolicy(EventRequest.SUSPEND_ALL); prepare.enable();
            }
            EventSet weak=null, closer=null;
            boolean end=false;
            int stage=0;
            while (!end) {
                var batch=vm.eventQueue().remove(15_000);
                require(batch!=null);
                boolean parked=false;
                for(var e:batch) {
                    if (e instanceof ClassPrepareEvent ready) {
                        var type=ready.referenceType();
                        if(type.name().equals("reftracker.RefTracker")) {
                            for(int line:new int[]{before,after,rearm}) {
                                var brk=requests.createBreakpointRequest(type.locationsOfLine(line).get(0));
                                brk.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD); brk.enable();
                            }
                        } else {
                            var brk=requests.createBreakpointRequest(type.methodsByName("republished").get(0).location());
                            brk.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD); brk.enable();
                        }
                    } else if(e instanceof BreakpointEvent brk) {
                        String actor=brk.thread().name();
                        if (actor.equals("stale-A")) {
                            weak=batch; parked=true;
                            if(stage==0) {
                                require(brk.location().lineNumber()==before);
                                proc.getOutputStream().write('P'); proc.getOutputStream().flush();
                            } else { require(stage==2 && brk.location().lineNumber()==after); closer.resume(); }
                            stage++;
                        } else if(actor.equals("closer-A")) {
                            require(stage==1 && brk.location().lineNumber()==rearm);
                            stage++; closer=batch; parked=true; weak.resume();
                        } else if(brk.location().method().name().equals("republished")) {
                            require(stage==3); stage++; weak.resume();
                        }
                    } else if (e instanceof VMDeathEvent || e instanceof VMDisconnectEvent) end=true;
                }
                if (!end && !parked) batch.resume();
            }
            require(stage==4 && proc.waitFor(10,TimeUnit.SECONDS));
            System.out.write(proc.getInputStream().readAllBytes());
            System.err.write(proc.getErrorStream().readAllBytes());
            require(proc.exitValue()==0);
        } finally { if(proc.isAlive()) proc.destroyForcibly(); }
    }
}
