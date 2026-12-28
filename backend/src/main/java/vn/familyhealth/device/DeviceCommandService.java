package vn.familyhealth.device;

import java.util.*;
import java.time.*;
import org.slf4j.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import vn.familyhealth.alert.AlertEngine;

@Service
public class DeviceCommandService {
    private static final Logger LOG=LoggerFactory.getLogger(DeviceCommandService.class);
    private final Db db;private final DeviceService devices;private final CommandGateway gateway;private final AuditService audit;
    private final AlertEngine alerts;
    public DeviceCommandService(Db db,DeviceService devices,CommandGateway gateway,AuditService audit,AlertEngine alerts) {
        this.db=db;this.devices=devices;this.gateway=gateway;this.audit=audit;this.alerts=alerts;
    }
    /** Database outbox: the stable command ID is retried until ACK or expiry. */
    public void dispatch() {
        if(!gateway.connected()) return;
        for(var row:db.rows("SELECT c.*,a.device_id FROM monitoring_commands c JOIN device_assignments a ON a.assignment_id=c.assignment_id WHERE c.state='PENDING' AND c.expires_at>:now AND (c.last_published_at IS NULL OR c.last_published_at<:retry) ORDER BY c.requested_at LIMIT 100",params("now",devices.now(),"retry",devices.now().minusSeconds(2)))) {
            var payload=new LinkedHashMap<String,Object>();payload.put("schema_version",1);
            for(String key:List.of("command_id","assignment_id","device_id","requested_at")) payload.put(key,row.get(key));
            payload.put("type",row.get("command_type"));payload.put("session_id",row.get("requested_session_id"));payload.put("expires_at",row.get("expires_at"));
            try {
                gateway.publish(Db.uuid(row,"device_id"),payload);
                db.update("UPDATE monitoring_commands SET last_published_at=:now WHERE command_id=:id AND state='PENDING'",params("now",devices.now(),"id",row.get("command_id")));
            } catch(Exception e) { LOG.warn("MQTT command delivery failed; command_id={}",row.get("command_id")); }
        }
    }
    @Transactional
    public void acknowledge(UUID topicDevice,DeviceProtocol.Ack ack) {
        devices.lockDevice(topicDevice);
        var row=db.required("SELECT c.*,a.device_id,a.profile_id,a.ended_at FROM monitoring_commands c JOIN device_assignments a ON a.assignment_id=c.assignment_id WHERE c.command_id=:id FOR UPDATE OF c",params("id",ack.command_id()));
        if(!topicDevice.equals(row.get("device_id")) || !ack.assignment_id().equals(row.get("assignment_id")) || !ack.session_id().equals(row.get("requested_session_id")))
            throw ApiException.bad("ACK không thuộc thiết bị, gán hoặc phiên của lệnh.");
        if(!"PENDING".equals(row.get("state"))) return; // QoS1 duplicates are harmless, never recreate a session.
        if(!DeviceService.time(row.get("expires_at")).isAfter(devices.now())) { timeout(row);return; }
        var at=DeviceService.stamp(ack.occurred_at());var requested=DeviceService.time(row.get("requested_at"));
        if(at.isBefore(requested.minusSeconds(5)) || at.isAfter(devices.now().plusSeconds(5))) throw ApiException.bad("Thời điểm ACK không hợp lệ.");
        if(at.isBefore(requested)) at=requested;
        // A positive ACK cannot resurrect an ended assignment.
        if(row.get("ended_at")!=null) throw ApiException.conflict("Gán thiết bị đã kết thúc.");
        if(ack.accepted()) {
            if("START".equals(row.get("command_type"))) {
                db.update("INSERT INTO monitoring_sessions(session_id,assignment_id,state,started_at) VALUES (:id,:assignment,'ACTIVE',:at)",params("id",ack.session_id(),"assignment",ack.assignment_id(),"at",at));
                db.update("UPDATE monitoring_commands SET session_id=:session WHERE command_id=:id",params("session",ack.session_id(),"id",ack.command_id()));
                alerts.started(Db.uuid(row,"profile_id"));
            } else {
                finishSession(ack.session_id(),"COMPLETED",at);
                alerts.stopped(Db.uuid(row,"profile_id"),"MONITORING_STOPPED");
            }
        }
        db.update("UPDATE monitoring_commands SET state=:state,acknowledged_at=:now,failure_reason=:reason WHERE command_id=:id",params("state",ack.accepted()?"ACKNOWLEDGED":"FAILED","now",devices.now(),"reason",ack.accepted()?null:"DEVICE_REJECTED","id",ack.command_id()));
        audit.record(null,"MONITORING_ACK","PROFILE",Db.uuid(row,"profile_id"),Map.of("command_id",ack.command_id(),"accepted",ack.accepted()));
    }
    @Transactional
    public void expire() {
        for(var candidate:db.rows("SELECT c.command_id,a.device_id FROM monitoring_commands c JOIN device_assignments a ON a.assignment_id=c.assignment_id WHERE c.state='PENDING' AND c.expires_at<=:now ORDER BY a.device_id",params("now",devices.now()))) {
            devices.lockDevice(Db.uuid(candidate,"device_id"));
            var row=db.required("SELECT * FROM monitoring_commands WHERE command_id=:id FOR UPDATE",params("id",candidate.get("command_id")));
            if("PENDING".equals(row.get("state")) && !DeviceService.time(row.get("expires_at")).isAfter(devices.now())) timeout(row);
        }
        for(var candidate:db.rows("SELECT device_id FROM devices WHERE connection_state='ONLINE' AND last_seen_at<=:cutoff ORDER BY device_id",params("cutoff",devices.offlineCutoff()))) {
            var d=devices.lockDevice(Db.uuid(candidate,"device_id"));
            if(!devices.online(d)) offline(Db.uuid(d,"device_id"));
        }
    }
    void offline(UUID device) {
        db.update("UPDATE devices SET connection_state='OFFLINE' WHERE device_id=:id",params("id",device));
        for(var row:db.rows("SELECT s.session_id,a.profile_id FROM monitoring_sessions s JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE s.state='ACTIVE' AND a.device_id=:id",params("id",device))) {
            alerts.offline(Db.uuid(row,"profile_id"),Db.uuid(row,"session_id"));finishSession(Db.uuid(row,"session_id"),"INTERRUPTED",devices.now());
        }
        db.update("UPDATE monitoring_commands SET state='FAILED',failure_reason='DEVICE_OFFLINE' WHERE state='PENDING' AND assignment_id IN (SELECT assignment_id FROM device_assignments WHERE device_id=:id)",params("id",device));
    }
    private void timeout(Map<String,Object> row) {
        db.update("UPDATE monitoring_commands SET state='TIMED_OUT',failure_reason='ACK_TIMEOUT' WHERE command_id=:id AND state='PENDING'",params("id",row.get("command_id")));
        if("STOP".equals(row.get("command_type"))) {
            finishSession(Db.uuid(row,"session_id"),"INTERRUPTED",devices.now());
            var assignment=db.required("SELECT profile_id FROM device_assignments WHERE assignment_id=:id",params("id",row.get("assignment_id")));alerts.stopped(Db.uuid(assignment,"profile_id"),"STOP_TIMEOUT");
        }
    }
    private void finishSession(UUID session,String state,OffsetDateTime at) {
        // Accepted device timestamps may lead server time by up to five seconds.
        // Closing must include every accepted measurement and the last raw sample.
        db.update("UPDATE monitoring_sessions s SET state=:state,ended_at=GREATEST(s.started_at,:at,"+
            "(SELECT MAX(m.measured_at) FROM health_measurements m WHERE m.session_id=s.session_id),"+
            "(SELECT MAX(c.measured_start_at + ((c.sample_count-1)/r.sample_rate_hz)*INTERVAL '1 second') FROM ppg_chunks c JOIN ppg_recordings r ON r.recording_id=c.recording_id WHERE r.session_id=s.session_id AND c.storage_state='STORED')) WHERE s.session_id=:id AND s.state='ACTIVE'",
            params("state",state,"at",at,"id",session));
    }
}
