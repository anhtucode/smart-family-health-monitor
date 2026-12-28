package vn.familyhealth.notification;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;

@Component @EnableScheduling @ConditionalOnProperty(name="app.notifications.jobs-enabled",havingValue="true",matchIfMissing=true)
public class PushJobs {
    private final PushDeliveryService deliveries;private final PushGateway gateway;
    public PushJobs(PushDeliveryService deliveries,PushGateway gateway) { this.deliveries=deliveries;this.gateway=gateway; }
    @Scheduled(fixedDelay=2000) public void dispatch() {
        var due=deliveries.due();if(due.isEmpty()) return;
        // Refresh credentials before acquiring any profile/grant locks.
        gateway.prepare();for(var id:due) deliveries.deliver(id);
    }
}
