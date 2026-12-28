package vn.familyhealth.device;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.*;
import org.springframework.stereotype.Component;
import vn.familyhealth.alert.AlertEngine;

@Component @EnableScheduling
@ConditionalOnProperty(name="app.monitoring.jobs-enabled",havingValue="true",matchIfMissing=true)
public class DeviceJobs {
    private final MqttConnection connection;private final DeviceCommandService commands;private final AlertEngine alerts;
    public DeviceJobs(MqttConnection connection,DeviceCommandService commands,AlertEngine alerts) { this.connection=connection;this.commands=commands;this.alerts=alerts; }
    @Scheduled(fixedDelay=1000) public void connect() { connection.ensureConnected(); }
    @Scheduled(fixedDelay=1000) public void expire() { commands.expire();alerts.expire(); }
    @Scheduled(fixedDelay=1000) public void dispatch() { commands.dispatch(); }
}
