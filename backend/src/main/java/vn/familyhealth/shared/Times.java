package vn.familyhealth.shared;

import java.time.*;
import java.time.temporal.ChronoUnit;

public final class Times {
    private Times() {}
    public static OffsetDateTime stamp(OffsetDateTime value) { return value.truncatedTo(ChronoUnit.MICROS); }
    public static OffsetDateTime now(Clock clock) { return stamp(OffsetDateTime.now(clock)); }
    public static OffsetDateTime read(Object value) { return value instanceof Instant i?i.atOffset(ZoneOffset.UTC):OffsetDateTime.parse(value.toString()); }
}
