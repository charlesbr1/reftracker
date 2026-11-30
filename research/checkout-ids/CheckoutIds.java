package bench;

import java.util.concurrent.TimeUnit;
import org.openjdk.jmh.annotations.*;

/** Measures a checked acquisition and return while an owner keeps the checkout live. */
@BenchmarkMode(Mode.Throughput)
@OutputTimeUnit(TimeUnit.SECONDS)
public class CheckoutIds {
    static final class TextFrame extends reftracker.RefTracker {
        int returns;
        TextFrame(String key) { id = key; }
        @Override protected void release() { returns++; }
    }

    static final class NumericFrame extends reftracker.RefTracker {
        int returns;
        NumericFrame(long key) { setCheckoutId(key); }
        @Override protected void release() { returns++; }
    }

    static final class BoxedFrame extends boxed.RefTracker {
        int returns;
        BoxedFrame(Long key) { id = key; }
        @Override protected void release() { returns++; }
    }

    @State(Scope.Benchmark)
    public static class Checkout {
        long query = 803467395813573923L;
        String same = Long.toString(query);
        String equal = new String(same.toCharArray());
        TextFrame text = new TextFrame(same);
        NumericFrame numeric = new NumericFrame(query);
        BoxedFrame boxed = new BoxedFrame(query);

        @TearDown public void checkReturns() {
            text.releaseReference();
            numeric.releaseReference();
            boxed.releaseReference();
            if (text.returns != 1 || numeric.returns != 1 || boxed.returns != 1)
                throw new AssertionError("Unbalanced rights");
        }
    }

    static void useText(TextFrame frame, String id) {
        if (!frame.acquireReference(id)) throw new AssertionError();
        frame.releaseReference();
    }

    @Benchmark public void sameString(Checkout checkout) {
        useText(checkout.text, checkout.same);
    }

    @Benchmark public void equalString(Checkout checkout) {
        useText(checkout.text, checkout.equal);
    }

    @Benchmark public void decimalString(Checkout checkout) {
        useText(checkout.text, Long.toString(checkout.query));
    }

    @Benchmark public void primitiveLong(Checkout checkout) {
        if (!checkout.numeric.acquireReference(checkout.query)) throw new AssertionError();
        checkout.numeric.releaseReference();
    }

    @Benchmark public void boxedLong(Checkout checkout) {
        if (!checkout.boxed.acquireReference(checkout.query)) throw new AssertionError();
        checkout.boxed.releaseReference();
    }
}
