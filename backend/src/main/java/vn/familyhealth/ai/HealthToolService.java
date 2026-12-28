package vn.familyhealth.ai;

import java.math.BigDecimal;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.device.MonitoringReadService;
import vn.familyhealth.health.HealthQueryService;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

/** Fixed business queries only. Neither the model nor the AI service supplies SQL. */
@Service
public class HealthToolService {
    public enum Tool { getLatestHealthData,getHealthHistory,getHealthStatistics,compareHealthPeriods,getAlertHistory }
    public record Request(UUID profileId,OffsetDateTime from,OffsetDateTime to,OffsetDateTime periodBFrom,OffsetDateTime periodBTo,Integer limit) {}
    private final Db db;private final PermissionService permissions;private final AuthService auth;
    private final HealthQueryService health;private final MonitoringReadService monitoring;
    public HealthToolService(Db db,PermissionService permissions,AuthService auth,HealthQueryService health,MonitoringReadService monitoring) {
        this.db=db;this.permissions=permissions;this.auth=auth;this.health=health;this.monitoring=monitoring;
    }
    @Transactional
    public Map<String,Object> execute(Actor previous,Tool tool,Request r) {
        if(r.profileId()==null) throw ApiException.bad("Cần chọn rõ hồ sơ, không suy luận từ tên người thân.");
        db.one("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",r.profileId())).orElseThrow(ApiException::denied);
        Actor actor=auth.currentSession(previous.userId(),previous.sessionId()).orElseThrow(ApiException::unauthorized);
        permissions.require(actor.userId(),r.profileId(),VIEW_HEALTH);
        if(tool==Tool.getLatestHealthData) {
            if(r.from()!=null || r.to()!=null || r.periodBFrom()!=null || r.periodBTo()!=null || r.limit()!=null) throw ApiException.bad("Tham số không phù hợp với tool.");
        } else {
            HealthQueryService.range(r.from(),r.to());
            if(tool==Tool.compareHealthPeriods) HealthQueryService.range(r.periodBFrom(),r.periodBTo());
            else if(r.periodBFrom()!=null || r.periodBTo()!=null) throw ApiException.bad("Chỉ tool so sánh nhận kỳ B.");
            if(r.limit()!=null && tool!=Tool.getHealthHistory && tool!=Tool.getAlertHistory) throw ApiException.bad("Tool này không nhận limit.");
        }
        Object data=switch(tool) {
            case getLatestHealthData -> latest(actor,r.profileId());
            case getHealthStatistics -> health.summary(actor,r.profileId(),r.from(),r.to());
            case compareHealthPeriods -> compare(actor,r);
            case getHealthHistory -> history(r,false);
            case getAlertHistory -> history(r,true);
        };
        return Map.of("tool",tool,"profile_id",r.profileId(),"data",data);
    }
    private Map<String,Object> latest(Actor actor,UUID profile) {
        var snapshot=monitoring.snapshot(actor,profile);
        // No stale value, device identifiers, storage references or cached previous-session sample enters AI context.
        return params("data_state",snapshot.get("data_state"),"measurement",snapshot.get("live_measurement") instanceof Map<?,?> m ?
            params("measured_at",m.get("measured_at"),"heart_rate",m.get("heart_rate"),"spo2",m.get("spo2"),"quality",m.get("quality"),"contact_detected",m.get("contact_detected")):null);
    }
    private Map<String,Object> compare(Actor actor,Request r) {
        var a=health.summary(actor,r.profileId(),r.from(),r.to());var b=health.summary(actor,r.profileId(),r.periodBFrom(),r.periodBTo());
        var deltas=new LinkedHashMap<String,Object>();
        for(String field:List.of("heart_rate_avg","spo2_avg")) {
            Object x=a.get(field),y=b.get(field);
            deltas.put(field,x instanceof Number && y instanceof Number ? new BigDecimal(y.toString()).subtract(new BigDecimal(x.toString())):null);
        }
        return params("period_a",a,"period_b",b,"delta_b_minus_a",deltas,"comparable",a.get("data_state").equals("AVAILABLE") && b.get("data_state").equals("AVAILABLE"),"interpretation","DESCRIPTIVE_ONLY");
    }
    private Map<String,Object> history(Request r,boolean alerts) {
        int limit=r.limit()==null?100:r.limit();if(limit<1 || limit>200) throw ApiException.bad("Tool giới hạn 1–200 bản ghi.");
        String sql=alerts ? "SELECT alert_id,event_type,lifecycle_state,triggered_at,cleared_at,clear_reason FROM alert_events WHERE profile_id=:profile AND triggered_at>=:from AND triggered_at<:to ORDER BY triggered_at DESC,alert_id DESC LIMIT :limit" :
            "SELECT m.measured_at,m.sequence_no,m.heart_rate,m.spo2,m.quality,m.contact_detected FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.profile_id=:profile AND m.measured_at>=:from AND m.measured_at<:to ORDER BY m.measured_at DESC,m.measurement_id DESC LIMIT :limit";
        var rows=db.rows(sql,params("profile",r.profileId(),"from",r.from(),"to",r.to(),"limit",limit+1));
        return Map.of("items",rows.stream().limit(limit).toList(),"has_more",rows.size()>limit,"data_state",rows.isEmpty()?"NO_DATA":"AVAILABLE","from",r.from(),"to",r.to(),"completeness","OBSERVED_ONLY","warning","Không tính thống kê trên danh sách có thể đã cắt; dùng getHealthStatistics.");
    }
}
