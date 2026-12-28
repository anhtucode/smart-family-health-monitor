package vn.familyhealth;

import java.time.*;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.*;
import vn.familyhealth.notification.PushGateway;

@TestConfiguration
public class AlertTestFixtures {
    @Bean @Primary MutableClock testClock() { return new MutableClock(); }
    @Bean @Primary RecordingPush testPush() { return new RecordingPush(); }
    static class MutableClock extends Clock {
        private volatile Instant fixed;
        @Override public ZoneId getZone() { return ZoneOffset.UTC; }
        @Override public Clock withZone(ZoneId zone) { return fixed==null?Clock.system(zone):Clock.fixed(fixed,zone); }
        @Override public Instant instant() { return fixed==null?Instant.now():fixed; }
        OffsetDateTime freeze() { fixed=Instant.now().truncatedTo(java.time.temporal.ChronoUnit.MICROS);return OffsetDateTime.ofInstant(fixed,ZoneOffset.UTC); }
        void advance(long seconds) { fixed=instant().plusSeconds(seconds); }
        void reset() { fixed=null; }
    }
    static class RecordingPush implements PushGateway {
        final List<Map<String,String>> calls=new CopyOnWriteArrayList<>();
        volatile Outcome next=Outcome.ACCEPTED;
        @Override public Result send(String platform,String endpoint,Map<String,String> ids) { calls.add(Map.copyOf(ids));return Result.of(next,"TEST_"+next); }
        void reset() { calls.clear();next=Outcome.ACCEPTED; }
    }
}
