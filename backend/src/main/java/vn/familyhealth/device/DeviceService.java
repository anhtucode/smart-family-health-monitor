package vn.familyhealth.device;

import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.profile.PermissionService.Permission.*;
import static vn.familyhealth.shared.Db.params;
import vn.familyhealth.alert.AlertEngine;

@Service
public class DeviceService {
    private static final String PUBLIC_FIELDS="device_id,serial_number,connection_state,firmware_version,last_connected_at,last_seen_at";
    private final Db db;private final PermissionService permissions;private final AuditService audit;private final Clock clock;
    private final int commandSeconds;private final int offlineSeconds;
    private final AlertEngine alerts;
    public DeviceService(Db db,PermissionService permissions,AuditService audit,Clock clock,
                         @Value("${app.monitoring.command-timeout-seconds:15}") int commandSeconds,
                         @Value("${app.monitoring.offline-seconds:30}") int offlineSeconds,AlertEngine alerts) {
        this.db=db;this.permissions=permissions;this.audit=audit;this.clock=clock;
        if(commandSeconds<1 || offlineSeconds<1) throw new IllegalArgumentException("Invalid monitoring timeouts");
        this.commandSeconds=commandSeconds;this.offlineSeconds=offlineSeconds;this.alerts=alerts;
    }
    static OffsetDateTime time(Object value) { return value instanceof Instant i ? i.atOffset(ZoneOffset.UTC) : OffsetDateTime.parse(value.toString()); }
    // PostgreSQL TIMESTAMPTZ stores microseconds; normalize before validation and persistence.
    static OffsetDateTime stamp(OffsetDateTime value) { return value.truncatedTo(java.time.temporal.ChronoUnit.MICROS); }
    OffsetDateTime now() { return stamp(OffsetDateTime.now(clock)); }
    OffsetDateTime offlineCutoff() { return now().minusSeconds(offlineSeconds); }
    Map<String,Object> lockDevice(UUID id) { return db.required("SELECT * FROM devices WHERE device_id=:id FOR UPDATE",params("id",id)); }

    /** Operator-only provisioning. Deliberately has no user-facing HTTP endpoint. */
    @Transactional
    public Map<String,Object> provision(String serial) {
        if(serial==null || serial.isBlank() || serial.length()>120) throw ApiException.bad("Mã thiết bị không hợp lệ.");
        UUID id=UUID.randomUUID();String secret=Tokens.generate();String enrollment=Tokens.generate();
        db.update("INSERT INTO devices(device_id,serial_number,credential_hash) VALUES (:id,:serial,:hash)",params("id",id,"serial",serial.trim(),"hash",Tokens.hash(secret)));
        var expires=now().plusDays(7);
        db.update("INSERT INTO device_enrollment_tokens(token_id,device_id,token_hash,expires_at) VALUES (:token,:device,:hash,:expires)",params("token",UUID.randomUUID(),"device",id,"hash",Tokens.hash(enrollment),"expires",expires));
        audit.record(null,"DEVICE_PROVISIONED","DEVICE",id);
        return Map.of("device_id",id,"serial_number",serial.trim(),"mqtt_username",id.toString(),"mqtt_password",secret,"enrollment_token",enrollment,"enrollment_expires_at",expires);
    }
    @Transactional
    public Map<String,Object> claim(Actor actor,String token) {
        if(!Tokens.validFormat(token)) throw ApiException.bad("Mã nhận thiết bị không hợp lệ.");
        var found=db.one("SELECT device_id FROM device_enrollment_tokens WHERE token_hash=:hash",params("hash",Tokens.hash(token)))
            .orElseThrow(()->ApiException.bad("Mã nhận thiết bị không hợp lệ hoặc đã hết hạn."));
        UUID device=Db.uuid(found,"device_id");var d=lockDevice(device);
        var t=db.required("SELECT * FROM device_enrollment_tokens WHERE token_hash=:hash FOR UPDATE",params("hash",Tokens.hash(token)));
        if(t.get("claimed_at")!=null || !time(t.get("expires_at")).isAfter(now()) || d.get("claimed_by")!=null)
            throw ApiException.conflict("Thiết bị đã được nhận hoặc mã đã hết hạn.");
        db.update("UPDATE devices SET claimed_by=:user WHERE device_id=:id",params("user",actor.userId(),"id",device));
        db.update("UPDATE device_enrollment_tokens SET claimed_at=:now WHERE token_id=:id",params("now",now(),"id",t.get("token_id")));
        audit.record(actor.userId(),"DEVICE_CLAIMED","DEVICE",device);
        return db.required("SELECT "+PUBLIC_FIELDS+" FROM devices WHERE device_id=:id",params("id",device));
    }
    public List<Map<String,Object>> owned(Actor a) {
        return db.rows("SELECT "+PUBLIC_FIELDS+" FROM devices WHERE claimed_by=:user ORDER BY serial_number",params("user",a.userId()));
    }
    @Transactional
    public Map<String,Object> assign(Actor a,UUID device,UUID profile) {
        var d=lockDevice(device);
        permissions.require(a.userId(),profile,MANAGE_DEVICE);
        if(!a.userId().equals(d.get("claimed_by"))) throw ApiException.denied();
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        if(db.exists("SELECT assignment_id FROM device_assignments WHERE ended_at IS NULL AND (device_id=:device OR profile_id=:profile)",params("device",device,"profile",profile)))
            throw ApiException.conflict("Thiết bị hoặc hồ sơ đã có một gán đang hiệu lực.");
        UUID id=UUID.randomUUID();db.update("INSERT INTO device_assignments(assignment_id,device_id,profile_id,assigned_at) VALUES (:id,:device,:profile,:now)",params("id",id,"device",device,"profile",profile,"now",now()));
        audit.record(a.userId(),"DEVICE_ASSIGNED","DEVICE",device,Map.of("profile_id",profile,"assignment_id",id));
        return db.required("SELECT * FROM device_assignments WHERE assignment_id=:id",params("id",id));
    }
    @Transactional
    public void unassign(Actor a,UUID device) {
        lockDevice(device);
        var assignment=db.required("SELECT * FROM device_assignments WHERE device_id=:id AND ended_at IS NULL",params("id",device));
        permissions.require(a.userId(),Db.uuid(assignment,"profile_id"),MANAGE_DEVICE);
        UUID id=Db.uuid(assignment,"assignment_id");
        if(db.exists("SELECT session_id FROM monitoring_sessions WHERE assignment_id=:id AND state='ACTIVE'",params("id",id)) ||
            db.exists("SELECT command_id FROM monitoring_commands WHERE assignment_id=:id AND state='PENDING'",params("id",id)))
            throw ApiException.conflict("Cần dừng giám sát và xử lý lệnh đang chờ trước khi hủy gán.");
        if(db.exists("SELECT session_id FROM monitoring_sessions WHERE assignment_id=:id AND ended_at>:now",params("id",id,"now",now())))
            throw ApiException.conflict("Mốc dữ liệu thiết bị đi trước đồng hồ máy chủ; thử hủy gán lại sau vài giây.");
        db.update("UPDATE device_assignments SET ended_at=:now WHERE assignment_id=:id",params("now",now(),"id",id));
        alerts.stopped(Db.uuid(assignment,"profile_id"),"DEVICE_UNASSIGNED");
        audit.record(a.userId(),"DEVICE_UNASSIGNED","DEVICE",device,Map.of("assignment_id",id,"profile_id",assignment.get("profile_id")));
    }
    public Map<String,Object> status(Actor a,UUID profile) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        return readStatus(profile);
    }
    public Map<String,Object> managementStatus(Actor a,UUID profile) {
        permissions.require(a.userId(),profile,MANAGE_DEVICE);
        return readStatus(profile);
    }
    private Map<String,Object> readStatus(UUID profile) {
        var result=new LinkedHashMap<String,Object>();
        var assignment=db.one("SELECT a.assignment_id,d."+PUBLIC_FIELDS.replace(",",",d.")+" FROM device_assignments a JOIN devices d ON d.device_id=a.device_id WHERE a.profile_id=:id AND a.ended_at IS NULL",params("id",profile));
        if(assignment.isEmpty()) return Map.of("assigned",false);
        result.putAll(assignment.get());result.put("assigned",true);
        result.put("connection_state",online(assignment.get())?"ONLINE":"OFFLINE");
        result.put("session",db.one("SELECT session_id,state,started_at,ended_at FROM monitoring_sessions WHERE assignment_id=:id ORDER BY started_at DESC LIMIT 1",params("id",result.get("assignment_id"))).orElse(null));
        result.put("pending_command",db.one("SELECT command_id,command_type,state,requested_at,expires_at FROM monitoring_commands WHERE assignment_id=:id AND state='PENDING'",params("id",result.get("assignment_id"))).orElse(null));
        return result;
    }
    boolean online(Map<String,Object> d) { return "ONLINE".equals(d.get("connection_state")) && d.get("last_seen_at")!=null && time(d.get("last_seen_at")).isAfter(offlineCutoff()); }
    @Transactional
    public Map<String,Object> command(Actor a,UUID profile,String type) {
        var assignment=db.required("SELECT assignment_id,device_id FROM device_assignments WHERE profile_id=:id AND ended_at IS NULL",params("id",profile));
        UUID device=Db.uuid(assignment,"device_id");var d=lockDevice(device);
        permissions.require(a.userId(),profile,MANAGE_DEVICE);
        // The assignment may have ended while this request waited for the device lock.
        UUID id=Db.uuid(assignment,"assignment_id");
        db.required("SELECT assignment_id FROM device_assignments WHERE assignment_id=:id AND ended_at IS NULL",params("id",id));
        var pending=db.one("SELECT * FROM monitoring_commands WHERE assignment_id=:id AND state='PENDING'",params("id",id));
        if(pending.isPresent()) {
            if(type.equals(pending.get().get("command_type"))) return publicCommand(pending.get());
            throw ApiException.conflict("Có một lệnh khác đang chờ thiết bị xác nhận.");
        }
        if(!online(d)) throw ApiException.conflict("Thiết bị đang offline hoặc heartbeat đã hết hạn.");
        var active=db.one("SELECT session_id FROM monitoring_sessions WHERE assignment_id=:id AND state='ACTIVE'",params("id",id));
        if(type.equals("START") && active.isPresent()) throw ApiException.conflict("Giám sát đang hoạt động.");
        if(type.equals("STOP") && active.isEmpty()) throw ApiException.conflict("Không có phiên giám sát đang hoạt động.");
        UUID session=type.equals("START")?UUID.randomUUID():Db.uuid(active.orElseThrow(),"session_id");
        UUID command=UUID.randomUUID();var current=now();
        db.update("INSERT INTO monitoring_commands(command_id,assignment_id,command_type,state,requested_by,session_id,requested_session_id,requested_at,expires_at) VALUES (:id,:assignment,:type,'PENDING',:user,:session,:requestedSession,:now,:expires)",
            params("id",command,"assignment",id,"type",type,"user",a.userId(),"session",type.equals("STOP")?session:null,"requestedSession",session,"now",current,"expires",current.plusSeconds(commandSeconds)));
        audit.record(a.userId(),"MONITORING_"+type+"_REQUESTED","PROFILE",profile,Map.of("command_id",command,"assignment_id",id));
        return publicCommand(db.required("SELECT * FROM monitoring_commands WHERE command_id=:id",params("id",command)));
    }
    public Map<String,Object> commandStatus(Actor a,UUID command) {
        var row=db.required("SELECT c.*,a.profile_id FROM monitoring_commands c JOIN device_assignments a ON a.assignment_id=c.assignment_id WHERE c.command_id=:id",params("id",command));
        permissions.require(a.userId(),Db.uuid(row,"profile_id"),MANAGE_DEVICE);return publicCommand(row);
    }
    static Map<String,Object> publicCommand(Map<String,Object> row) {
        var result=new LinkedHashMap<String,Object>();
        for(String key:List.of("command_id","assignment_id","command_type","state","requested_session_id","requested_at","expires_at","acknowledged_at","failure_reason")) result.put(key,row.get(key));
        return result;
    }
}
