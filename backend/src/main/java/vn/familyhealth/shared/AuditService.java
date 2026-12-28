package vn.familyhealth.shared;

import java.util.UUID;
import java.util.Map;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.core.JsonProcessingException;
import org.springframework.stereotype.Service;
import static vn.familyhealth.shared.Db.params;

@Service
public class AuditService {
    private final Db db;private final ObjectMapper json;
    public AuditService(Db db,ObjectMapper json) { this.db=db;this.json=json; }
    public void record(UUID actor,String action,String type,UUID target) {
        record(actor,action,type,target,Map.of());
    }
    public void record(UUID actor,String action,String type,UUID target,Map<String,?> details) {
        final String encoded;
        try { encoded=json.writeValueAsString(details); }
        catch(JsonProcessingException e) { throw new IllegalStateException("Cannot serialize audit details",e); }
        db.update("INSERT INTO audit_logs(audit_id,actor_user_id,action,target_type,target_id,details) VALUES (:id,:actor,:action,:type,:target,:details)",
            params("id",UUID.randomUUID(),"actor",actor,"action",action,"type",type,"target",target,"details",encoded));
    }
}
