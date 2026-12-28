package vn.familyhealth.knowledge;

import org.junit.jupiter.api.Test;
import org.springframework.boot.DefaultApplicationArguments;
import org.springframework.context.ConfigurableApplicationContext;
import vn.familyhealth.device.*;
import static org.mockito.Mockito.*;
import static org.assertj.core.api.Assertions.*;

class OperatorBoundaryTest {
    @Test void combinedOperatorCommandsCannotMutateEitherTargetRegardlessOfRunnerOrder() {
        var service=mock(KnowledgeAdminService.class);var exporter=mock(DeviceProvisioningExport.class);var context=mock(ConfigurableApplicationContext.class);
        var args=new DefaultApplicationArguments("--app.knowledge-admin.email=operator@example.test","--app.provision.serial=device");
        var knowledge=new KnowledgeAdminRunner(service,context,"operator@example.test","grant");
        var device=new ProvisionDeviceRunner(exporter,context,"device","target/never-created.json","ssl://localhost:8883","");
        assertThatThrownBy(()->knowledge.run(args)).isInstanceOf(IllegalArgumentException.class);assertThatThrownBy(()->device.run(args)).isInstanceOf(IllegalArgumentException.class);
        verifyNoInteractions(service,exporter);
    }
}
