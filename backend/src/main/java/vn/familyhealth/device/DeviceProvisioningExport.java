package vn.familyhealth.device;

import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.*;
import vn.familyhealth.shared.ApiException;

@Service
public class DeviceProvisioningExport {
    private final DeviceService devices;private final ObjectMapper json;
    public DeviceProvisioningExport(DeviceService devices,ObjectMapper json) { this.devices=devices;this.json=json; }
    @Transactional(rollbackFor=IOException.class)
    public Path write(String serial,Path output,String brokerUri,String caFile) throws IOException {
        Path root=Path.of(".runtime").toAbsolutePath().normalize();Path target=output.toAbsolutePath().normalize();
        if(!target.startsWith(root) || target.equals(root)) throw ApiException.bad("File cấp thiết bị phải ở trong .runtime của dự án.");
        Files.createDirectories(target.getParent());
        // CREATE_NEW protects an earlier export. Only our newly created file is cleaned on rollback.
        Files.createFile(target);
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCompletion(int status) { if(status!=STATUS_COMMITTED) try { Files.deleteIfExists(target); } catch(IOException e) { /* A failed export remains private under .runtime. */ } }
        });
        var data=new LinkedHashMap<>(devices.provision(serial));
        data.put("simulator_config",Map.of("broker_uri",brokerUri,"device_id",data.get("device_id"),"mqtt_password",data.get("mqtt_password"),"ca_file",caFile));
        Files.write(target,json.writerWithDefaultPrettyPrinter().writeValueAsBytes(data),StandardOpenOption.TRUNCATE_EXISTING);return target;
    }
}
