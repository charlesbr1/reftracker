import com.sun.jdi.Bootstrap;
import com.sun.jdi.event.*;
import com.sun.jdi.request.EventRequest;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

/** Reproduces the stock exhaustion with the exact 2017 class. Only the schedule is controlled. */
public class RetourRetarde {
    static final class Item extends RefTracker {
        final ArrayBlockingQueue<Item> free = new ArrayBlockingQueue<>(1);
        int returned;
        void checkout(String name) { id = name; }
        @Override protected void release() { returned++; free.add(this); }
    }
    static void require(boolean b) { if (!b) throw new AssertionError(); }
    static int rights(Item item) throws ReflectiveOperationException {
        var field=RefTracker.class.getDeclaredField("refCount");
        field.setAccessible(true);
        return ((AtomicInteger) field.get(item)).get();
    }
    static void resumePrevious() { System.out.flush(); }
    static void replay() throws Exception {
        var item=new Item();
        item.checkout("A");
        require(item.acquireReference("A") && item.acquireReference("A"));
        var late=Thread.ofPlatform().daemon().name("late-reader").start(item::releaseReference);
        require(System.in.read() == 'P' && rights(item) == 2);
        item.releaseReference();
        item.releaseReference();
        require(item.free.size() == 1 && item.returned == 1 && rights(item) == 1);
        resumePrevious();
        late.join(5000);
        require(!late.isAlive() && rights(item) == 2);
        require(item.free.remove() == item);
        item.checkout("B");
        require(item.acquireReference("B") && item.acquireReference("B"));
        item.releaseReference(); item.releaseReference(); item.releaseReference();
        require(item.free.isEmpty() && item.returned == 1 && rights(item) == 1);
        System.out.println("2017: A a rendu ses trois droits. Le compteur réarmé à 1 passe à 2 au réveil du lecteur retardé.");
        System.out.println("B a rendu ses trois droits. Compteur résiduel = 1, pool vide, aucun retour pour B.");
    }
    static void run(Path source) throws Exception {
        var lines=Files.readAllLines(source);
        int line=0;
        for (int i=0; i<lines.size(); ++i) if (lines.get(i).contains("boolean ok = null == id")) line=i+1;
        require(line>0);
        var launcher=Bootstrap.virtualMachineManager().defaultConnector();
        var args=launcher.defaultArguments();
        args.get("main").setValue("RetourRetarde child");
        args.get("options").setValue("-cp \""+System.getProperty("java.class.path")+"\"");
        var vm=launcher.launch(args);
        var process=vm.process();
        try {
            for(String cls: new String[]{"RefTracker","RetourRetarde"}) {
                var req=vm.eventRequestManager().createClassPrepareRequest();
                req.addClassFilter(cls); req.setSuspendPolicy(EventRequest.SUSPEND_ALL); req.enable();
            }
            EventSet parked=null;
            boolean done=false;
            while(!done) {
                var events=vm.eventQueue().remove(12000);
                require(events!=null);
                boolean hold=false;
                for(var event:events) {
                    if(event instanceof ClassPrepareEvent c) {
                        var type=c.referenceType();
                        var location=type.name().equals("RefTracker") ? type.locationsOfLine(line).get(0) :
                                type.methodsByName("resumePrevious").get(0).location();
                        var req=vm.eventRequestManager().createBreakpointRequest(location);
                        req.setSuspendPolicy(EventRequest.SUSPEND_EVENT_THREAD); req.enable();
                    } else if(event instanceof BreakpointEvent b) {
                        if(b.location().method().name().equals("resumePrevious")) {
                            require(parked!=null); parked.resume();
                        } else if(b.thread().name().equals("late-reader")) {
                            parked=events; hold=true;
                            process.getOutputStream().write('P'); process.getOutputStream().flush();
                        }
                    } else if(event instanceof VMDeathEvent || event instanceof VMDisconnectEvent) done=true;
                }
                if(!hold && !done) events.resume();
            }
            require(parked!=null && process.waitFor(12,TimeUnit.SECONDS));
            System.out.write(process.getInputStream().readAllBytes());
            System.err.write(process.getErrorStream().readAllBytes());
            require(process.exitValue()==0);
        } finally { if(process.isAlive()) process.destroyForcibly(); }
    }
    public static void main(String[] args) throws Exception {
        if (args[0].equals("child")) replay(); else run(Path.of(args[0]));
    }
}
