package vn.familyhealth.device;

import java.nio.file.Path;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.stereotype.Component;

/** One-shot operator command; never exposed to an application user or AI tool. */
@Component @ConditionalOnProperty(name="app.provision.serial")
public class ProvisionDeviceRunner implements ApplicationRunner {
    private final DeviceProvisioningExport exporter;private final ConfigurableApplicationContext context;
    private final String serial,output,uri,ca;
    public ProvisionDeviceRunner(DeviceProvisioningExport exporter,ConfigurableApplicationContext context,
                                 @Value("${app.provision.serial}") String serial,@Value("${app.provision.output}") String output,
                                 @Value("${app.mqtt.uri}") String uri,@Value("${app.mqtt.ca-file}") String ca) {
        this.exporter=exporter;this.context=context;this.serial=serial;this.output=output;this.uri=uri;this.ca=ca;
    }
    @Override public void run(ApplicationArguments args) throws Exception {
        if(args.containsOption("app.knowledge-admin.email")) throw new IllegalArgumentException("Run one operator command at a time");
        Path file=exporter.write(serial,Path.of(output),uri,ca);
        System.out.println("Private device enrollment export created: "+file);
        SpringApplication.exit(context,()->0);
    }
}
