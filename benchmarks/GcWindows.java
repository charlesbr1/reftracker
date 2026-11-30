package bench;

import java.nio.file.Path;
import java.time.Instant;
import java.util.ArrayList;
import java.util.Comparator;
import jdk.jfr.Event;
import jdk.jfr.Name;
import jdk.jfr.Recording;
import jdk.jfr.StackTrace;
import jdk.jfr.consumer.RecordingFile;

/** Measures completion of an entire 16-frame handoff and timestamps G1 pauses on the same clock. */
public final class GcWindows {
    @Name("bench.HandoffWindow")
    @StackTrace(false)
    static final class Window extends Event {
        int index;
    }

    static void run(String mode, int size, int count, Path path) throws Exception {
        var pipeline = new SlowHandoff.Pipeline();
        pipeline.implementation = mode;
        pipeline.bytes = size;
        pipeline.start();
        try (var recording = new Recording()) {
            recording.enable(Window.class).withoutThreshold().withoutStackTrace();
            recording.enable("jdk.GCPhasePause").withoutThreshold().withoutStackTrace();
            recording.enable("jdk.DataLoss");
            recording.start();
            var event = new Window();
            long until = System.nanoTime() + 1_500_000_000L;
            event.index = -1;
            do {
                event.begin();
                pipeline.drain(pipeline.submit());
                event.end();
                event.commit();
            } while (System.nanoTime() < until);

            for (int i = 0; i < count; i++) {
                event.index = i;
                event.begin();
                pipeline.drain(pipeline.submit());
                event.end();
                event.commit();
            }
            recording.stop();
            recording.dump(path);
        } finally {
            pipeline.finish();
        }
    }

    record Pause(long start, long end) {}

    static long nanos(Instant t) {
        return t.getEpochSecond() * 1_000_000_000L + t.getNano();
    }

    // Decode in a separate process so recording analysis cannot perturb the measurement.
    static void read(Path path, int count) throws Exception {
        long[] starts = new long[count];
        long[] ends = new long[count];
        var pauses = new ArrayList<Pause>();
        try (var file = new RecordingFile(path)) {
            while (file.hasMoreEvents()) {
                var e = file.readEvent();
                switch (e.getEventType().getName()) {
                    case "bench.HandoffWindow" -> {
                        int i = e.getInt("index");
                        if (i < 0) continue;
                        if (i >= count || starts[i] != 0) throw new AssertionError("Invalid window index");
                        starts[i] = nanos(e.getStartTime());
                        ends[i] = nanos(e.getEndTime());
                    }
                    case "jdk.GCPhasePause" -> pauses.add(new Pause(nanos(e.getStartTime()), nanos(e.getEndTime())));
                    case "jdk.DataLoss" -> throw new AssertionError("Incomplete recording");
                }
            }
        }
        pauses.sort(Comparator.comparingLong(Pause::start));
        for (int j = 1; j < pauses.size(); j++) {
            if (pauses.get(j).start < pauses.get(j - 1).end) throw new AssertionError("Nested top-level pauses");
        }
        for (int i = 0, p = 0; i < count; i++) {
            long start = starts[i], end = ends[i];
            if (start == 0 || end <= start || (i > 0 && start < ends[i - 1]))
                throw new AssertionError("Missing or overlapping window");
            while (p < pauses.size() && pauses.get(p).end <= start) p++;
            long overlap = 0;
            for (int j = p; j < pauses.size() && pauses.get(j).start < end; j++) {
                var pause = pauses.get(j);
                overlap += Math.min(pause.end, end) - Math.max(pause.start, start);
            }
            System.out.println((start - starts[0]) + "," + (end - start) + "," + overlap);
        }
    }

    public static void main(String[] args) throws Exception {
        if (args[0].equals("read")) read(Path.of(args[1]), Integer.parseInt(args[2]));
        else run(args[0], Integer.parseInt(args[1]), Integer.parseInt(args[2]), Path.of(args[3]));
    }
}
