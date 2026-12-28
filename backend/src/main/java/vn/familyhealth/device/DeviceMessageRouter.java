package vn.familyhealth.device;

import java.util.UUID;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.validation.Validator;
import org.springframework.stereotype.Component;
import vn.familyhealth.auth.Tokens;
import vn.familyhealth.shared.ApiException;

@Component
public class DeviceMessageRouter {
    private final ObjectMapper json;private final Validator validator;private final DeviceIngestionService ingestion;private final DeviceCommandService commands;private final PpgService ppg;
    public DeviceMessageRouter(ObjectMapper json,Validator validator,DeviceIngestionService ingestion,DeviceCommandService commands,PpgService ppg) { this.json=json;this.validator=validator;this.ingestion=ingestion;this.commands=commands;this.ppg=ppg; }
    public void accept(String topic,byte[] bytes,boolean retained) {
        if(retained || bytes.length>262144) throw ApiException.bad("Không nhận telemetry retained hoặc payload quá lớn.");
        String[] parts=topic.split("/",-1);
        if(parts.length<3 || !parts[0].equals("devices")) throw ApiException.bad("Topic không hợp lệ.");
        final UUID device;
        try { device=UUID.fromString(parts[1]); } catch(IllegalArgumentException e) { throw ApiException.bad("Device topic không hợp lệ."); }
        String path=String.join("/",java.util.Arrays.copyOfRange(parts,2,parts.length));
        switch(path) {
            case "status" -> { var m=decode(bytes,DeviceProtocol.Status.class);identity(device,m.device_id());ingestion.status(device,m); }
            case "events" -> { var m=decode(bytes,DeviceProtocol.Ack.class);identity(device,m.device_id());commands.acknowledge(device,m); }
            case "telemetry/measurements" -> {
                var m=decode(bytes,DeviceProtocol.Measurement.class);identity(device,m.device_id());
                try { ingestion.measurement(device,m,Tokens.hash(json.writeValueAsString(m))); }
                catch(com.fasterxml.jackson.core.JsonProcessingException e) { throw new IllegalStateException(e); }
            }
            case "telemetry/ppg-chunks" -> {
                var m=decode(bytes,DeviceProtocol.PpgChunk.class);identity(device,m.device_id());
                try { ppg.ingest(device,m,Tokens.hash(json.writeValueAsString(m))); }
                catch(com.fasterxml.jackson.core.JsonProcessingException e) { throw new IllegalStateException(e); }
            }
            default -> throw ApiException.bad("Topic chưa được hỗ trợ.");
        }
    }
    private void identity(UUID topic,UUID payload) { if(!topic.equals(payload)) throw ApiException.bad("Danh tính payload khác MQTT topic."); }
    private <T> T decode(byte[] bytes,Class<T> type) {
        final T dto;
        try { dto=json.readValue(bytes,type); } catch(java.io.IOException e) { throw ApiException.bad("JSON thiết bị không hợp lệ."); }
        if(dto==null || !validator.validate(dto).isEmpty()) throw ApiException.bad("Schema thiết bị không hợp lệ.");
        return dto;
    }
}
