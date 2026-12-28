package vn.familyhealth.realtime;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component @EnableScheduling @ConditionalOnProperty(name="app.realtime.jobs-enabled",havingValue="true",matchIfMissing=true)
public class RealtimeJobs {
    private final RealtimeHub hub;
    public RealtimeJobs(RealtimeHub hub) { this.hub=hub; }
    @Scheduled(fixedDelay=1000) public void tick() { hub.publish(); }
}
