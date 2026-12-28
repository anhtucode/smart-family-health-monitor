package vn.familyhealth.device;

import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

/** One snapshot contract for REST and permission-checked WebSocket delivery. */
@Service
public class MonitoringReadService {
    private final Db db;private final PermissionService permissions;private final DeviceService devices;private final int freshSeconds;
    public MonitoringReadService(Db db,PermissionService permissions,DeviceService devices,@Value("${app.monitoring.fresh-seconds:15}") int freshSeconds) { this.db=db;this.permissions=permissions;this.devices=devices;this.freshSeconds=freshSeconds; }
    public Map<String,Object> snapshot(Actor a,UUID profile) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        var state=devices.status(a,profile);var result=new LinkedHashMap<String,Object>();result.put("monitoring",state);
        var latest=db.one("SELECT m.* FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.profile_id=:id AND a.ended_at IS NULL ORDER BY m.measured_at DESC,m.sequence_no DESC,m.measurement_id DESC LIMIT 1",params("id",profile));
        String status;
        if(!Boolean.TRUE.equals(state.get("assigned"))) status="UNASSIGNED";
        else if(!"ONLINE".equals(state.get("connection_state"))) status="OFFLINE";
        else if(!(state.get("session") instanceof Map<?,?> session) || !"ACTIVE".equals(session.get("state"))) status="STOPPED";
        else if(latest.isEmpty() || !latest.get().get("session_id").equals(session.get("session_id"))) status="NO_DATA";
        else if(DeviceService.time(latest.get().get("measured_at")).isBefore(devices.now().minusSeconds(freshSeconds))) status="STALE";
        else if(!Boolean.TRUE.equals(latest.get().get("contact_detected"))) status="NO_CONTACT";
        else if(!"VALID".equals(latest.get().get("quality"))) status=latest.get().get("quality").toString();
        else status="CURRENT";
        result.put("data_state",status);result.put("live_measurement",status.equals("CURRENT")?publicMeasurement(latest.orElseThrow()):null);
        result.put("latest_measurement",latest.map(this::publicMeasurement).orElse(null));return result;
    }
    private Map<String,Object> publicMeasurement(Map<String,Object> source) { var row=new LinkedHashMap<>(source);row.remove("payload_hash");return row; }
}
