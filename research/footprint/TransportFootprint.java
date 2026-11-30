import com.lmax.disruptor.BusySpinWaitStrategy;
import com.lmax.disruptor.RingBuffer;
import com.lmax.disruptor.Sequence;
import java.lang.reflect.Array;
import java.lang.reflect.Modifier;
import java.util.ArrayDeque;
import java.util.IdentityHashMap;
import java.util.Map;
import java.util.TreeMap;
import java.util.concurrent.ArrayBlockingQueue;
import reftracker.RefTracker;

/** Measures unique live transport objects, before workers or payload instances are attached. */
public final class TransportFootprint {
    private static final class Slot { Object item; }

    // The measured SPSC fixture's producer and relay sequences live outside the
    // array wrapper. The optional two-cursor shape shows the marginal footprint
    // of storing both counters in the wrapper rather than its surroundings.
    private static final class SpscArrayShape {
        final Object[] items;
        SpscArrayShape(int capacity) { items = new Object[capacity]; }
    }

    private static final class SpscWithCursorsShape {
        final Object[] items;
        long nextWrite;
        long nextRead;
        SpscWithCursorsShape(int capacity) { items = new Object[capacity]; }
    }

    private record Count(int objects, long bytes) {
        Count plus(Count more) { return new Count(objects + more.objects, bytes + more.bytes); }
    }

    private static Map<String, Count> graph(Object excluded, Object... roots) throws ReflectiveOperationException {
        var visited = new IdentityHashMap<Object, Boolean>();
        var pending = new ArrayDeque<Object>();
        var totals = new TreeMap<String, Count>();
        for (Object root : roots) pending.addLast(root);

        while (!pending.isEmpty()) {
            Object object = pending.removeFirst();
            if (object == excluded || visited.put(object, Boolean.TRUE) != null) continue;
            if (object instanceof Thread || object instanceof Class<?> || object instanceof RefTracker) {
                throw new IllegalStateException("Expected unstarted empty transport, encountered " + object.getClass());
            }
            Class<?> type = object.getClass();
            totals.merge(type.getTypeName(), new Count(1, RefTrackerFootprint.size(object)), Count::plus);

            if (type.isArray()) {
                if (!type.getComponentType().isPrimitive()) {
                    for (int i = 0; i < Array.getLength(object); i++) {
                        Object element = Array.get(object, i);
                        if (element != null) pending.addLast(element);
                    }
                }
                continue;
            }
            for (Class<?> owner = type; owner != null; owner = owner.getSuperclass()) {
                for (var field : owner.getDeclaredFields()) {
                    if (Modifier.isStatic(field.getModifiers()) || field.getType().isPrimitive()) continue;
                    if (!field.trySetAccessible()) {
                        String module = owner.getModule().getName();
                        throw new IllegalStateException("Cannot read " + field + "; try --add-opens "
                                + module + "/" + owner.getPackageName() + "=ALL-UNNAMED");
                    }
                    Object referent = field.get(object);
                    if (referent != null) pending.addLast(referent);
                }
            }
        }
        return totals;
    }

    private static Count total(Map<String, Count> classes) {
        return classes.values().stream().reduce(new Count(0, 0), Count::plus);
    }

    private static void measure(int capacity, String name, Object transport, Sequence relayGate)
            throws ReflectiveOperationException {
        Count transportOnly = total(graph(relayGate, transport));
        Map<String, Count> withGate = graph(null, transport, relayGate);
        Count complete = total(withGate);
        System.out.printf("%d\t%s\t%d\t%d\t%d\t%d%n", capacity, name, transportOnly.objects(),
                transportOnly.bytes(), complete.objects(), complete.bytes());
        for (var entry : withGate.entrySet()) {
            System.out.printf("# %s\t%d\t%d%n", entry.getKey(), entry.getValue().objects(), entry.getValue().bytes());
        }
    }

    private static Object actualSpsc(Class<?> type, int capacity) throws ReflectiveOperationException {
        try {
            var constructor = type.getDeclaredConstructor(int.class);
            constructor.setAccessible(true);
            return constructor.newInstance(capacity);
        } catch (NoSuchMethodException e) {
            // The timed fixture has a fixed four-slot, no-argument constructor.
            if (capacity != 4) return null;
            var constructor = type.getDeclaredConstructor();
            constructor.setAccessible(true);
            return constructor.newInstance();
        }
    }

    public static void main(String[] args) throws ReflectiveOperationException {
        Class<?>[] exactTypes = new Class<?>[args.length];
        for (int i = 0; i < args.length; i++) exactTypes[i] = Class.forName(args[i]);
        RefTrackerFootprint.printVmLayout();
        System.out.println("capacity\ttransport\tobjects_without_relay_gate\tbytes_without_relay_gate"
                + "\tobjects_with_relay_gate\tbytes_with_relay_gate");
        for (int capacity : new int[]{4, 16}) {
            Sequence gate = new Sequence();
            var disruptor = RingBuffer.createSingleProducer(Slot::new, capacity, new BusySpinWaitStrategy());
            disruptor.addGatingSequences(gate);
            measure(capacity, "disruptorSingleProducer", disruptor, gate);
            measure(capacity, "arrayBlockingQueue", new ArrayBlockingQueue<>(capacity), gate);
            measure(capacity, "spscArrayShape", new SpscArrayShape(capacity), gate);
            measure(capacity, "spscWithCursorsShape", new SpscWithCursorsShape(capacity), gate);
            for (Class<?> exactType : exactTypes) {
                Object exact = actualSpsc(exactType, capacity);
                if (exact != null) measure(capacity, exactType.getName(), exact, gate);
            }
        }
    }
}
