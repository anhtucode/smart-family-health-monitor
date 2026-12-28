package vn.familyhealth.alert;

import java.time.Clock;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.MANAGE_ALERT;

@Service
public class AlertRuleService {
    public enum Metric { HEART_RATE,SPO2 }
    public record Rule(Metric metric,Double minValue,Double maxValue,int durationSeconds,boolean enabled) {}
    private final Db db;private final PermissionService permissions;private final AuditService audit;private final Clock clock;
    public AlertRuleService(Db db,PermissionService permissions,AuditService audit,Clock clock) { this.db=db;this.permissions=permissions;this.audit=audit;this.clock=clock; }
    void lockProfile(UUID profile) { db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile)); }
    static final String FIELDS="rule_id,profile_id,metric,min_value,max_value,duration_seconds,enabled,version,effective_from";
    public List<Map<String,Object>> list(Actor a,UUID profile) { permissions.require(a.userId(),profile,MANAGE_ALERT);return db.rows("SELECT "+FIELDS+" FROM alert_rules WHERE profile_id=:id ORDER BY rule_id",params("id",profile)); }
    @Transactional
    public Map<String,Object> create(Actor a,UUID profile,Rule rule) {
        lockProfile(profile);permissions.require(a.userId(),profile,MANAGE_ALERT);validate(rule);
        if(db.count("SELECT COUNT(*) FROM alert_rules WHERE profile_id=:id",params("id",profile))>=20) throw ApiException.conflict("Tối đa 20 quy tắc cho một hồ sơ.");
        UUID id=UUID.randomUUID();db.update("INSERT INTO alert_rules(rule_id,profile_id,metric,min_value,max_value,duration_seconds,enabled,effective_from) VALUES (:id,:profile,:metric,:min,:max,:duration,:enabled,:now)",params("id",id,"profile",profile,"metric",rule.metric().name(),"min",rule.minValue(),"max",rule.maxValue(),"duration",rule.durationSeconds(),"enabled",rule.enabled(),"now",Times.now(clock)));
        audit.record(a.userId(),"ALERT_RULE_CREATED","PROFILE",profile,details(id,rule,1));return get(profile,id);
    }
    @Transactional
    public Map<String,Object> update(Actor a,UUID profile,UUID id,int version,Rule rule) {
        lockProfile(profile);permissions.require(a.userId(),profile,MANAGE_ALERT);validate(rule);var old=get(profile,id);
        if(((Number)old.get("version")).intValue()!=version) throw ApiException.conflict("Quy tắc đã thay đổi; tải lại trước khi lưu.");
        clear(id,"RULE_CHANGED");
        db.update("UPDATE alert_rules SET metric=:metric,min_value=:min,max_value=:max,duration_seconds=:duration,enabled=:enabled,version=version+1,effective_from=:now,breach_started_at=NULL,breach_side=NULL,last_evaluated_at=NULL,last_sequence_no=NULL,last_session_id=NULL WHERE rule_id=:id",params("id",id,"metric",rule.metric().name(),"min",rule.minValue(),"max",rule.maxValue(),"duration",rule.durationSeconds(),"enabled",rule.enabled(),"now",Times.now(clock)));
        audit.record(a.userId(),"ALERT_RULE_UPDATED","PROFILE",profile,details(id,rule,version+1));return get(profile,id);
    }
    private Map<String,Object> details(UUID id,Rule rule,int version) { return params("rule_id",id,"version",version,"metric",rule.metric(),"min",rule.minValue(),"max",rule.maxValue(),"duration_seconds",rule.durationSeconds(),"enabled",rule.enabled()); }
    Map<String,Object> get(UUID profile,UUID id) { return db.required("SELECT "+FIELDS+" FROM alert_rules WHERE rule_id=:id AND profile_id=:profile",params("id",id,"profile",profile)); }
    void clear(UUID rule,String reason) { db.update("UPDATE alert_events SET lifecycle_state='CLEARED',cleared_at=:now,clear_reason=:reason WHERE rule_id=:id AND lifecycle_state='ACTIVE'",params("now",Times.now(clock),"reason",reason,"id",rule)); }
    private void validate(Rule r) {
        if(r.metric()==null || (r.minValue()==null && r.maxValue()==null) || r.durationSeconds()<0 || r.durationSeconds()>3600) throw ApiException.bad("Quy tắc cần metric, ngưỡng và thời gian duy trì 0–3600 giây.");
        for(Double v:new Double[]{r.minValue(),r.maxValue()}) if(v!=null && (!Double.isFinite(v) || (r.metric()==Metric.SPO2?(v<0 || v>100):v<=0))) throw ApiException.bad("Ngưỡng nằm ngoài miền giá trị kỹ thuật.");
        if(r.minValue()!=null && r.maxValue()!=null && r.minValue()>=r.maxValue()) throw ApiException.bad("Ngưỡng dưới phải nhỏ hơn ngưỡng trên.");
    }
}
