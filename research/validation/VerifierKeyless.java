package reftracker;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Exercises the last return of an instance whose current checkout has no key. */
public final class VerifierKeyless {
    private static final class Instance extends RefTracker {
        int callbacks;
        int input;
        int result;
        Runnable onRecycle;

        @Override protected void release() {
            require(id == null, "text key survived retirement");
            callbacks++;
            if (onRecycle != null) onRecycle.run();
        }
    }

    private static void require(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }

    private static void mixedReentrantReuse() {
        var instance = new Instance();
        instance.onRecycle = () -> {
            switch (instance.callbacks) {
                case 1 -> {
                    instance.setCheckoutId(0L);
                    require(!instance.acquireReference("0"), "numeric zero matched a text key");
                    require(instance.acquireReference(0L), "fresh numeric zero could not be acquired");
                    instance.releaseReference(0L);
                    require(instance.callbacks == 1, "numeric checkout recycled early");
                    instance.releaseReference();
                }
                case 2 -> {
                    require(!instance.acquireReference(0L), "idle numeric zero was accepted");
                    instance.releaseReference();
                }
                case 3 -> {
                    instance.setCheckoutId("0");
                    require(!instance.acquireReference(0L), "text zero matched a numeric key");
                    require(instance.acquireReference("0"), "fresh text zero could not be acquired");
                    instance.releaseReference("0");
                    require(instance.callbacks == 3, "text checkout recycled early");
                    instance.releaseReference();
                }
                default -> require(instance.callbacks == 4, "duplicate reentrant callback");
            }
        };
        instance.releaseReference();
        require(instance.callbacks == 4, "lost a reentrant callback");
        instance.onRecycle = null;

        for (int i = 0; i < 128; i++) {
            require(!instance.acquireReference(0L) && !instance.acquireReference("0"),
                    "an idle instance still accepted a key");
            instance.releaseReference();
            instance.setCheckoutId(0L);
            instance.releaseReference(0L);
            instance.setCheckoutId("0");
            instance.releaseReference("0");
            require(instance.callbacks == 4 + 3 * (i + 1), "mixed recycle count diverged");
        }
    }

    private static void visibilityOnLastReturn() throws Exception {
        var instance = new Instance();
        var current = RefTracker.class.getDeclaredField("current");
        current.setAccessible(true);
        Object cell = current.get(instance);
        Class<?> cellType = cell.getClass();
        var lookup = MethodHandles.privateLookupIn(cellType, MethodHandles.lookup());
        VarHandle rights = lookup.findVarHandle(cellType, "rights", long.class);

        instance.input = 41;
        Thread finalOwner = Thread.currentThread();
        instance.onRecycle = () -> {
            require(Thread.currentThread() == finalOwner, "wrong thread recycled the instance");
            require(instance.result == 42, "last return did not observe the previous owner's write");
        };
        require(instance.retainOwnedReference(), "could not reserve the second owner's right");
        var writer = new FutureTask<Void>(() -> {
            try {
                require(instance.input == 41, "transferred right did not publish the input");
                instance.result = instance.input + 1;
            } finally {
                instance.releaseReference();
            }
            return null;
        });
        Thread.ofPlatform().daemon().start(writer);

        // Use an opaque snapshot to choose the sole-owner path without acquiring the
        // writer's payload write. Join only after the callback has read that payload.
        long start = System.nanoTime();
        while ((long) rights.getOpaque(cell) != 2L) {
            require(System.nanoTime() - start < TimeUnit.SECONDS.toNanos(10), "writer did not return its right");
            Thread.onSpinWait();
        }
        instance.releaseReference();
        writer.get(10, TimeUnit.SECONDS);
        require(instance.callbacks == 1, "two owners must recycle exactly once");
    }

    public static void main(String[] args) throws Exception {
        mixedReentrantReuse();
        visibilityOnLastReturn();
        System.out.println("OK keyless last return, reentrant mixed keys, and previous-owner visibility");
    }
}
