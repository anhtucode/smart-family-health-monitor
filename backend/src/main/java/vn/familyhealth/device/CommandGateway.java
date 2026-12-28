package vn.familyhealth.device;

import java.util.UUID;
import java.util.Map;

public interface CommandGateway {
    boolean connected();
    void publish(UUID device,Map<String,Object> command) throws Exception;
}
