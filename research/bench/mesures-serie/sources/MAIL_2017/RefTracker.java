
import java.util.concurrent.atomic.AtomicInteger;


public abstract class RefTracker {

/*
 * Abstract class intended to add multi-thread safety to shared instances for lifecycle management.
 * It defines a counter attached to the instance, refCount, initialized to 1. When decreased to 0 the
 * unimplemented abstract release() instance method is called, at this point the calling thread is ensured
 * that no other ones are using this instance.
 * Typical usage would be :
 *
 * // from creating thread
 * RefTracker refTrackedObject = RefTrackedObject.new(id);
 * try {
 *     refTrackedObject.doThings();
 * } finally {
 *     refTrackedObject.releaseReference();
 *     refTrackedObject = null;
 * }
 *
 * // from any thread
 * if(refTrackedObject.acquireReference(id)
 *  try {
 *      refTrackedObject.doThings();
 *  } finally {
 *      refTrackedObject.releaseReference();
 *      refTrackedObject = null;
 *  }
 * ...
 * // from one creating thread to others
 * RefTracker refTrackedObject = RefTrackedObject.new(id);
 * int max = nbThreads
 * for(; --max != 0 && refTrackedObject.acquireReference(id););
 * for(; max++ < nbThreads;)
 *     threadPool.giveTask(refTrackedObject)
 * refTrackedObject = null;
 *
 * // in a working thread
 * ... code before should never fail
 *  refTrackedObject = getTask();
 *  try {
 *      refTrackedObject.doThings();
 *  } finally {
 *      refTrackedObject.releaseReference();
 *      refTrackedObject = null;
 *  }
 *
 * The thread who call releaseReference() in last will call release() method and is ensured
 * to be only last one using this instance.
 */


    protected volatile String id;
    private final AtomicInteger refCount = new AtomicInteger(1);

    private static final int MAX_FREE_LOOP = Integer.MAX_VALUE / 4;

    protected abstract void release();

    /*
     * Try to acquire a right to use the instance, return true if success.
     * If success, the instance is ensured to be thread safe until a call to releaseReference() is made.
     * In other cases, we should consider the instance has been released and bypass.
     *
     * Lock free.
     */
    public final boolean acquireReference(String id) {
        int condition = MAX_FREE_LOOP; // a security counter but following 2 loops are not supposed to loop so much...
        int activeLoop = 10000;
        do { // first 'while' loop reads refCount each time, trying to increase its value attribute if no other
            int value;                                                 // threads try to do it at the same time
            while ((value = refCount.get()) > 0 && id.equals(this.id)) // check instance was not released
                if (refCount.compareAndSet(value, value + 1)) // if success, the refCount was almost safely updated
                    return id.equals(this.id) || releaseReference(null, this); // if 'id' didn't change we are safe,
                    // else we are in a scheduling issue : releaseReference() revert incrementation and return false
            // Other cases = other scheduling issues before an update : wait for a consistent state
            if (activeLoop == 0) Thread.yield(); // yield after a specific loop time
            else activeLoop--;
        } while (id.equals(this.id) && 0 != --condition); // wait and check for 'id' to change,
        if(0 == condition)
            System.err.println("Unexpected thread inter-blockage in acquireReference(), aborting");
        return false;
    }

    public final void releaseReference(String id) {
        releaseReference(id, this);
    }

    public final void releaseReference() {
        releaseReference(id, this);
    }

    /*
     * Release a previously acquired instance, if not used anymore.
     * If 'id' argument is null, the call is internal and came from acquireReference(),
     * when a revert is needed due to a scheduling issue.
     *
     * Wait free on HotSpot.
     */
    private static boolean releaseReference(String id, RefTracker self) {
        boolean recycle = self.refCount.decrementAndGet() == 0; // true for 1 thread at once and when he can recycle
        boolean ok = null == id || // null if coming from acquireReference(), was scheduling issue and a revert is needed
                     id.equals(self.id); // if coming from releaseReference(), this.id read is ok, hopping 99,9% of time
        // if ok is false, scheduling issue happened from releaseReference(), have to rollback :
        // -> the instance was already released and we should not have decremented refCount (bug from calling code)
        // -> other threads in acquireReference() may be waiting on this refCount change to return
        if((ok || self.refCount.incrementAndGet() <= 0) && recycle) { //  begin of atomic section
            self.id = null;
            self.refCount.set(1); // update of this value is ensured to always appears after this.id was updated
            self.release();
        }
        return false;
    }

}

