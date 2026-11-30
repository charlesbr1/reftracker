package reftracker;

import java.lang.invoke.MethodHandles;
import java.lang.invoke.VarHandle;
import java.util.Objects;
import java.util.function.Consumer;

/**
 * Tracks ownership of one reusable object across threads. Each checkout starts with one
 * right. A handoff transfers responsibility for returning the right and leaves the
 * counter unchanged. The final return calls {@link #release()} on the returning thread.
 * A VM error can interrupt this thread after it consumes the right and before it calls
 * {@code release()}. Retrying a raw return can spend a right from a later checkout.
 *
 * <p>Fill the payload before publishing the object through a thread-safe channel.
 * Set a checkout id before publication if clients will acquire by id. Use exactly one
 * stable key per checkout and keep it distinct from any checkout of this object that
 * a delayed request could still name. A holder may read the payload until it transfers
 * or returns its right. Coordinate concurrent writes separately. Each right must be returned
 * exactly once, including rights for deliveries that were rejected.
 *
 * <p>The counter protocol is wait-free assuming bounded atomic primitives. Transferring
 * an owned right leaves the counter untouched. Sharing and returning owned rights
 * allocate no tracker objects on their normal path. JVM scheduling, allocation,
 * application callbacks and the delivery channel have their own progress properties.
 */
public abstract class RefTracker {
    private static final long RIGHT = 2L;
    private static final long CLOSED = 1L;
    private static final long ADMISSION_WATERMARK = 0xffff_ffffL;
    private static final long MAX_ADMITTED_PROBES = Integer.MAX_VALUE;

    private static final class Cell {
        private static final long SEALED = Long.MIN_VALUE;
        private static final VarHandle RIGHTS;
        private static final VarHandle PINS;
        private static final VarHandle STANDBY;
        private static final VarHandle STARTS;
        private static final long PROBE_LIMIT = 1L << 62;
        static {
            try {
                MethodHandles.Lookup lookup = MethodHandles.lookup();
                RIGHTS = lookup.findVarHandle(Cell.class, "rights", long.class);
                PINS = lookup.findVarHandle(Cell.class, "pins", long.class);
                STANDBY = lookup.findVarHandle(Cell.class, "standby", Cell.class);
                STARTS = lookup.findVarHandle(Cell.class, "starts", long.class);
            } catch (ReflectiveOperationException failure) {
                throw new ExceptionInInitializerError(failure);
            }
        }

        private volatile long rights = RIGHT;
        // Low bits count acquired pins, including any abandoned during a VM failure.
        // The high bit seals this cell after a revival or ticket exhaustion.
        private volatile long pins;
        private volatile Cell standby;
        // Lifetime tickets belong to the physical cell, across in-place checkouts.
        private volatile long starts;

        private boolean admitProbe() {
            // At most one prechecked increment per live thread can cross the limit.
            long observed = starts;
            if (observed >= 0 && observed < PROBE_LIMIT) {
                long ticket = (long) STARTS.getAndAdd(this, 1L);
                if (ticket >= 0 && ticket < PROBE_LIMIT - 1) return true;
                PINS.getAndBitwiseOr(this, SEALED);
                return ticket == PROBE_LIMIT - 1;
            }
            PINS.getAndBitwiseOr(this, SEALED);
            return false;
        }

        // Every weak acquisition prepares a successor before it can pin or revive zero.
        // A failed strong CAS means another thread installed a fresh successor.
        private void ensureStandby() {
            if (standby == null) STANDBY.compareAndSet(this, null, new Cell());
        }
    }

    /**
     * Identifies the current checkout for checked acquisition. Direct handoff may leave it null.
     * When using an id, assign it before publication and keep it stable
     * until retirement. Choose a value distinct from any checkout a caller may still name.
     * The tracker clears this field before invoking {@link #release()}.
     */
    protected volatile String id;
    // Each numeric lookup tests one volatile field. Zero has its own presence bit
    // so an idle frame matches no key and all 64-bit values remain available.
    private volatile long numericId;
    private volatile boolean zeroId;
    private volatile Cell current = new Cell();

    /** Creates a tracker with one right for its initial owner. */
    protected RefTracker() {}

    /**
     * Shallow-copies the subclass payload and starts the copy with one unkeyed right.
     * The subclass controls how its payload and stock should be copied.
     * @return a copy with independent tracking state
     * @throws CloneNotSupportedException if the subclass does not implement {@link Cloneable}
     */
    @Override
    protected Object clone() throws CloneNotSupportedException {
        Cell fresh = new Cell();
        RefTracker copy = (RefTracker) super.clone();
        copy.current = fresh;
        copy.id = null;
        copy.numericId = 0L;
        copy.zeroId = false;
        return copy;
    }

    /**
     * Sets the text key for a freshly checked-out object. Call one setter once,
     * after filling the payload and before publication. Assigning {@link #id}
     * directly on a fresh checkout is equivalent.
     * @throws IllegalStateException if the checkout already has an id
     * @throws NullPointerException if the key is null on a fresh checkout
     * @param key non-null checkout id
     */
    protected final void setCheckoutId(String key) {
        requireUnsetId();
        id = Objects.requireNonNull(key, "key");
    }

    /**
     * Sets the numeric key for a freshly checked-out object. Call one setter once,
     * after filling the payload and before publication.
     * @throws IllegalStateException if the checkout already has an id
     * @param key checkout id, including zero or either signed limit
     */
    protected final void setCheckoutId(long key) {
        requireUnsetId();
        if (key == 0L) zeroId = true;
        else numericId = key;
    }

    private void requireUnsetId() {
        if (id != null || numericId != 0L || zeroId)
            throw new IllegalStateException("Checkout already has an id");
    }

    /**
     * Recycles the object after the last right has been returned. Clear payload references
     * as needed before making the object available in the pool. Once it is published,
     * another thread may start the next checkout before this method returns.
     */
    protected abstract void release();

    /**
     * Tries to acquire a right on the checkout identified by {@code expectedId}.
     * The caller may hold an old Java reference. On success it must return the right
     * after its last access. A first probe on a counter cell may allocate a spare cell. Each cell admits
     * at most 2<sup>62</sup> probes over its lifetime and is replaced on final return
     * after its last ticket is used.
     *
     * @param expectedId checkout id, compared using {@link String#equals(Object)}
     * @return true if acquired, false if the checkout has changed, is closing, or its admission limit is reached
     * @throws NullPointerException if the id is null
     */
    public final boolean acquireReference(String expectedId) {
        return acquireById(Objects.requireNonNull(expectedId, "expectedId"), 0L);
    }

    /**
     * Tries to acquire a right by numeric checkout id using primitive equality.
     * @param expectedId numeric checkout to acquire
     * @return true if the caller acquired a right and must return it
     * @see #acquireReference(String)
     */
    public final boolean acquireReference(long expectedId) {
        return acquireById(null, expectedId);
    }

    private boolean matches(String text, long number) {
        if (text != null) return text.equals(id);
        return number == 0L ? zeroId : numericId == number;
    }

    private boolean acquireById(String text, long number) {
        Cell cell = current;
        if (!matches(text, number)) return false;
        cell.ensureStandby();
        if (!cell.admitProbe()) return false;
        Cell.PINS.getAndAdd(cell, 1L);
        try {
            // The void increment leaves no result store outside the handler.
            if ((cell.pins & Long.MAX_VALUE) > MAX_ADMITTED_PROBES) return false;
            if (current != cell || !matches(text, number)) return false;
            long observed = cell.rights;
            if ((observed & CLOSED) != 0 || (observed >>> 1) >= ADMISSION_WATERMARK) return false;
            long previous = (long) Cell.RIGHTS.getAndAdd(cell, RIGHT);
            // A successful acquisition from zero holds its right until the mark is visible.
            if (previous == 0L) Cell.PINS.getAndBitwiseOr(cell, Cell.SEALED);
            return (previous & CLOSED) == 0;
        } finally {
            Cell.PINS.getAndAdd(cell, -1L);
        }
    }

    /**
     * Adds one right while the caller holds its own right.
     *
     * @return true if the extra right was added
     * @see #retainOwnedReferences(int)
     */
    public final boolean retainOwnedReference() {
        return retainOwnedReferences(1);
    }

    /**
     * Adds rights in one counter update. The caller must hold its own right throughout
     * the call. Each concurrent caller needs a distinct right. A successful caller is
     * responsible for the added rights until it transfers or returns them.
     *
     * @param additional number of rights to add, or zero to keep the current count
     * @return true on success, false if the admission limit prevents the addition
     * @throws IllegalArgumentException if the argument is negative
     */
    public final boolean retainOwnedReferences(int additional) {
        if (additional < 0) throw new IllegalArgumentException("Negative number of additional rights");
        if (additional == 0) return true;
        Cell cell = current;
        // The raw word can use bit 63. Decode the unsigned count with >>>.
        if ((cell.rights >>> 1) > ADMISSION_WATERMARK - additional) return false;
        Cell.RIGHTS.getAndAdd(cell, RIGHT * additional);
        return true;
    }

    /**
     * Returns one owned right if the supplied id matches. A mismatched id leaves the
     * counter unchanged. Repeating a return for the same checkout can consume another
     * holder's right.
     *
     * @param expectedId checkout id, or null to return the right unconditionally
     */
    public final void releaseReference(String expectedId) {
        if (expectedId == null || expectedId.equals(id)) releaseReference();
    }

    /**
     * Returns one owned right only if the numeric checkout id matches.
     * The id identifies the checkout. Each successful return consumes a right.
     * A mismatch leaves the caller responsible for its right.
     * @param expectedId numeric checkout id, including zero
     */
    public final void releaseReference(long expectedId) {
        if (matches(null, expectedId)) releaseReference();
    }

    /**
     * Returns one owned right after the holder's final access. The caller must have
     * acquired, retained or received this right and must return it exactly once.
     * A duplicate raw return can spend another holder's right. For idempotent
     * close, transfer this right once to {@link PoolCheckout#scoped(RefTracker)}.
     * If recycling throws, the right has already been consumed and the callback
     * may already have placed the instance back in stock.
     */
    public final void releaseReference() {
        if (tryRetire()) release();
    }

    /**
     * Runs the action synchronously if a right can be acquired. Returns the right
     * even if the action throws. The action may transfer an additional right it owns.
     *
     * @param <T> tracked object type
     * @param item object to inspect
     * @param expectedId checkout to acquire
     * @param action work to perform while the right is held
     * @return true if the action ran to completion, false if acquisition failed
     * @throws NullPointerException if any argument is null
     */
    public static <T extends RefTracker> boolean tryUse(T item, String expectedId, Consumer<? super T> action) {
        Objects.requireNonNull(action, "action");
        if (!item.acquireReference(expectedId)) return false;
        return useAcquired(item, action);
    }

    /**
     * Runs an action while holding a right on the matching numeric checkout.
     * @param <T> tracked object type
     * @param item object to inspect
     * @param expectedId numeric checkout to acquire
     * @param action work to perform while the right is held
     * @return true if the action ran to completion, false if acquisition failed
     * @see #tryUse(RefTracker, String, Consumer)
     */
    public static <T extends RefTracker> boolean tryUse(T item, long expectedId, Consumer<? super T> action) {
        Objects.requireNonNull(action, "action");
        if (!item.acquireReference(expectedId)) return false;
        return useAcquired(item, action);
    }

    private static <T extends RefTracker> boolean useAcquired(T item, Consumer<? super T> action) {
        try {
            action.accept(item);
        } catch (Throwable failure) {
            dropAfterFailure(item, failure);
            throw failure;
        }
        item.releaseReference();
        return true;
    }

    private static void dropAfterFailure(RefTracker item, Throwable failure) {
        try {
            item.releaseReference();
        } catch (Throwable cleanupFailure) {
            if (cleanupFailure != failure) failure.addSuppressed(cleanupFailure);
        }
    }

    /**
     * Acquires a right and wraps it for try-with-resources. A successful call creates
     * a handle. Use and close it on the acquiring thread.
     *
     * @param <T> tracked object type
     * @param item object to borrow
     * @param expectedId checkout to acquire
     * @return an open handle, or null if acquisition failed
     * @throws NullPointerException if the object or id is null
     */
    public static <T extends RefTracker> Borrow<T> tryBorrow(T item, String expectedId) {
        if (!item.acquireReference(expectedId)) return null;
        return borrowAcquired(item);
    }

    /**
     * Acquires a scoped right on a numeric checkout. Use and close it on the acquiring thread.
     * @param <T> tracked object type
     * @param item object to borrow
     * @param expectedId numeric checkout to acquire
     * @return an open handle, or null if acquisition failed
     * @see #tryBorrow(RefTracker, String)
     */
    public static <T extends RefTracker> Borrow<T> tryBorrow(T item, long expectedId) {
        if (!item.acquireReference(expectedId)) return null;
        return borrowAcquired(item);
    }

    static <T extends RefTracker> Borrow<T> borrowAcquired(T item) {
        try {
            return new Borrow<>(item);
        } catch (Error failure) {
            dropAfterFailure(item, failure);
            throw failure;
        }
    }

    /**
     * An owned right scoped to the acquiring thread.
     *
     * @param <T> tracked object type
     */
    public static final class Borrow<T extends RefTracker> implements AutoCloseable {
        private volatile Thread owner;
        private T item;

        private Borrow(T item) {
            this.item = item;
            owner = Thread.currentThread();
        }

        /**
         * Returns the object while this handle is open on the acquiring thread.
         * @return the borrowed object
         * @throws IllegalStateException if the handle is closed or used on a different thread
         */
        public T get() {
            if (owner != Thread.currentThread()) throw new IllegalStateException("Use an open borrow on its owning thread");
            return item;
        }

        /**
         * Returns the right once. Closing an already closed handle has no effect.
         * @throws IllegalStateException if an open handle is closed on a different thread
         */
        @Override public void close() {
            Thread thread = owner;
            if (thread == null) return;
            if (thread != Thread.currentThread()) throw new IllegalStateException("Close an open borrow on its owning thread");
            T held = item;
            owner = null;
            try {
                item = null;
            } catch (Error failure) {
                // The handle is closed and still owes its first return.
                item = null;
                dropAfterFailure(held, failure);
                throw failure;
            }
            held.releaseReference();
        }
    }

    // End this frame before invoking a possibly reentrant application callback.
    private boolean tryRetire() {
        Cell cell = current;
        // We keep our own right until this CAS, so the checkout cannot change.
        long observed = cell.rights;
        boolean last = observed == RIGHT;
        // The sole holder of an unkeyed checkout cannot gain a concurrent co-owner.
        // This volatile snapshot observes earlier returns, and the count is ready for reuse.
        if (last && id == null && numericId == 0L && !zeroId && cell.pins == 0) {
            return true;
        }
        if (Cell.RIGHTS.compareAndSet(cell, observed, last ? CLOSED : observed - RIGHT)) {
            if (!last) return false;
        } else {
            // Only a weak acquisition can revive zero after our decrement. It
            // forces detachment before a different checkout can reuse this cell.
            long previous = (long) Cell.RIGHTS.getAndAdd(cell, -RIGHT);
            if (previous != RIGHT || !Cell.RIGHTS.compareAndSet(cell, 0L, CLOSED)) return false;
        }
        id = null;
        if (numericId != 0L) numericId = 0L;
        else if (zeroId) zeroId = false;
        if (cell.pins != 0) {
            Cell successor = cell.standby;
            // Retiring this identity permanently lets Java collect a detached
            // cell as soon as readers finish, without retaining its descendants.
            cell.standby = null;
            current = successor;
        } else {
            // In-flight operations that pin later must validate the checkout again.
            Cell.RIGHTS.setVolatile(cell, RIGHT);
        }
        return true;
    }
}
