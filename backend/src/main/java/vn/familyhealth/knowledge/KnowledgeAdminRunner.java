package vn.familyhealth.knowledge;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.stereotype.Component;

@Component @ConditionalOnProperty(name="app.knowledge-admin.email")
public class KnowledgeAdminRunner implements ApplicationRunner {
    private final KnowledgeAdminService service;private final ConfigurableApplicationContext context;private final String email,mode;
    public KnowledgeAdminRunner(KnowledgeAdminService service,ConfigurableApplicationContext context,@Value("${app.knowledge-admin.email}") String email,@Value("${app.knowledge-admin.mode}") String mode) { this.service=service;this.context=context;this.email=email;this.mode=mode; }
    @Override public void run(ApplicationArguments args) {
        if(!java.util.Set.of("grant","revoke").contains(mode) || args.containsOption("app.provision.serial")) throw new IllegalArgumentException("Choose grant/revoke and run one operator command at a time");
        service.setByOperator(email,mode.equals("grant"));System.out.println("Knowledge Admin access updated by operator.");SpringApplication.exit(context,()->0);
    }
}
