package vn.familyhealth.alert;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import vn.familyhealth.notification.NotificationService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

/** Serialized per profile, persistent duration state; never evaluates raw PPG as a clinical signal. */
@Service
public class AlertEngine {
    private final Db db;private final Clock clock;private final ObjectMapper json;private final NotificationService notifications;
    private final int freshSeconds,maxGapSeconds,offlineSeconds;
    public AlertEngine(Db db,Clock clock,ObjectMapper json,NotificationService notifications,
        @Value("${app.monitoring.fresh-seconds:15}") int freshSeconds,@Value("${app.alerts.max-gap-seconds:5}") int maxGapSeconds,@Value("${app.monitoring.offline-seconds:30}") int offlineSeconds) {
        this.db=db;this.clock=clock;this.json=json;this.notifications=notifications;this.freshSeconds=freshSeconds;this.maxGapSeconds=maxGapSeconds;this.offlineSeconds=offlineSeconds;
        if(freshSeconds<1 || maxGapSeconds<1 || offlineSeconds<1) throw new IllegalArgumentException("Alert timing settings must be positive");
    }
    private OffsetDateTime now() { return Times.now(clock); }
    private void lock(UUID profile) { db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile)); }
    @Transactional(propagation=Propagation.MANDATORY)
    public void measurement(UUID id) {
        var m=db.required("SELECT m.*,s.state AS session_state,a.profile_id,a.ended_at AS assignment_ended_at,d.connection_state,d.last_seen_at FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id JOIN devices d ON d.device_id=a.device_id WHERE m.measurement_id=:id",params("id",id));
        UUID profile=Db.uuid(m,"profile_id");lock(profile);
        if(!"ACTIVE".equals(m.get("session_state")) || m.get("assignment_ended_at")!=null) return;
        var at=Times.read(m.get("measured_at"));long sequence=((Number)m.get("sequence_no")).longValue();
        if(at.isBefore(now().minusSeconds(freshSeconds)) || !"ONLINE".equals(m.get("connection_state")) || m.get("last_seen_at")==null || Times.read(m.get("last_seen_at")).isBefore(now().minusSeconds(offlineSeconds))) return;
        // A delayed packet cannot change contact state or any newer evaluation.
        if(db.exists("SELECT measurement_id FROM health_measurements WHERE session_id=:session AND (measured_at>:at OR (measured_at=:at AND sequence_no>:seq))",params("session",m.get("session_id"),"at",at,"seq",sequence))) return;
        boolean contact=Boolean.TRUE.equals(m.get("contact_detected")),valid=contact && "VALID".equals(m.get("quality"));
        if(!contact) operational(profile,Db.uuid(m,"session_id"),"NO_CONTACT",id);
        else clearType(profile,"NO_CONTACT","CONTACT_RESTORED");
        if(!valid) { reset(profile,"DATA_UNAVAILABLE");return; }
        for(var rule:db.rows("SELECT * FROM alert_rules WHERE profile_id=:id AND enabled ORDER BY rule_id",params("id",profile))) {
            if(at.isBefore(Times.read(rule.get("effective_from")))) continue;
            var previous=rule.get("last_evaluated_at")==null?null:Times.read(rule.get("last_evaluated_at"));
            boolean sameSession=m.get("session_id").equals(rule.get("last_session_id"));
            if(sameSession && previous!=null && (at.isBefore(previous) || (at.isEqual(previous) && sequence<=((Number)rule.get("last_sequence_no")).longValue()))) continue;
            double value=((Number)m.get(rule.get("metric").equals("HEART_RATE")?"heart_rate":"spo2")).doubleValue();
            String side=rule.get("min_value")!=null && value<((Number)rule.get("min_value")).doubleValue()?"LOW":rule.get("max_value")!=null && value>((Number)rule.get("max_value")).doubleValue()?"HIGH":null;
            UUID ruleId=Db.uuid(rule,"rule_id");OffsetDateTime began=null;
            if(side==null) clearRule(ruleId,"RETURNED_TO_RANGE");
            else {
                boolean contiguous=sameSession && previous!=null && !at.isAfter(previous.plusSeconds(maxGapSeconds)) && side.equals(rule.get("breach_side"));
                if(!contiguous) clearRule(ruleId,"OBSERVATION_GAP");
                began=contiguous && rule.get("breach_started_at")!=null?Times.read(rule.get("breach_started_at")):at;
                if(!at.isBefore(began.plusSeconds(((Number)rule.get("duration_seconds")).longValue()))) {
                    var active=db.one("SELECT alert_id FROM alert_events WHERE rule_id=:rule AND lifecycle_state='ACTIVE'",params("rule",ruleId));
                    if(active.isPresent()) db.update("UPDATE alert_events SET last_measurement_id=:measurement,last_observed_at=:at WHERE alert_id=:id",params("measurement",id,"at",at,"id",active.get().get("alert_id")));
                    else {
                        var snapshot=params("rule_id",ruleId,"version",rule.get("version"),"metric",rule.get("metric"),"min_value",rule.get("min_value"),"max_value",rule.get("max_value"),"duration_seconds",rule.get("duration_seconds"),"breach_side",side,"condition_started_at",began,"trigger_value",value);
                        create(profile,Db.uuid(m,"session_id"),ruleId,"PHYSIOLOGICAL",id,at,snapshot);
                    }
                }
            }
            db.update("UPDATE alert_rules SET breach_started_at=:start,breach_side=:side,last_evaluated_at=:at,last_sequence_no=:seq,last_session_id=:session WHERE rule_id=:id",params("start",began,"side",side,"at",at,"seq",sequence,"session",m.get("session_id"),"id",ruleId));
        }
    }
    @Transactional(propagation=Propagation.MANDATORY)
    public void started(UUID profile) { lock(profile);reset(profile,"NEW_SESSION");clearType(profile,"OFFLINE","MONITORING_STARTED");clearType(profile,"NO_CONTACT","NEW_SESSION"); }
    @Transactional(propagation=Propagation.MANDATORY)
    public void stopped(UUID profile,String reason) { lock(profile);reset(profile,reason);clearType(profile,"OFFLINE",reason);clearType(profile,"NO_CONTACT",reason); }
    @Transactional(propagation=Propagation.MANDATORY)
    public void offline(UUID profile,UUID session) { lock(profile);reset(profile,"DEVICE_OFFLINE");clearType(profile,"NO_CONTACT","DEVICE_OFFLINE");operational(profile,session,"OFFLINE",null); }
    @Transactional(propagation=Propagation.MANDATORY)
    public void online(UUID profile) { lock(profile);clearType(profile,"OFFLINE","CONNECTION_RESTORED"); }
    @Transactional
    public void expire() {
        for(var row:db.rows("SELECT DISTINCT profile_id FROM alert_rules WHERE breach_started_at IS NOT NULL AND last_evaluated_at<:cutoff ORDER BY profile_id",params("cutoff",now().minusSeconds(freshSeconds)))) {
            UUID profile=Db.uuid(row,"profile_id");lock(profile);
            for(var rule:db.rows("SELECT rule_id FROM alert_rules WHERE profile_id=:profile AND breach_started_at IS NOT NULL AND last_evaluated_at<:cutoff",params("profile",profile,"cutoff",now().minusSeconds(freshSeconds)))) {
                UUID id=Db.uuid(rule,"rule_id");clearRule(id,"STALE_DATA");db.update("UPDATE alert_rules SET breach_started_at=NULL,breach_side=NULL WHERE rule_id=:id",params("id",id));
            }
        }
    }
    private void reset(UUID profile,String reason) {
        db.update("UPDATE alert_events SET lifecycle_state='CLEARED',cleared_at=:now,clear_reason=:reason WHERE profile_id=:profile AND event_type='PHYSIOLOGICAL' AND lifecycle_state='ACTIVE'",params("now",now(),"reason",reason,"profile",profile));
        db.update("UPDATE alert_rules SET breach_started_at=NULL,breach_side=NULL WHERE profile_id=:profile",params("profile",profile));
    }
    private void clearType(UUID profile,String type,String reason) { db.update("UPDATE alert_events SET lifecycle_state='CLEARED',cleared_at=:now,clear_reason=:reason WHERE profile_id=:profile AND event_type=:type AND lifecycle_state='ACTIVE'",params("now",now(),"reason",reason,"profile",profile,"type",type)); }
    private void clearRule(UUID rule,String reason) { db.update("UPDATE alert_events SET lifecycle_state='CLEARED',cleared_at=:now,clear_reason=:reason WHERE rule_id=:id AND lifecycle_state='ACTIVE'",params("now",now(),"reason",reason,"id",rule)); }
    private void operational(UUID profile,UUID session,String type,UUID measurement) {
        var active=db.one("SELECT alert_id FROM alert_events WHERE profile_id=:profile AND event_type=:type AND lifecycle_state='ACTIVE' AND rule_id IS NULL",params("profile",profile,"type",type));
        if(active.isEmpty()) create(profile,session,null,type,measurement,now(),null);
        else db.update("UPDATE alert_events SET last_observed_at=:at,last_measurement_id=COALESCE(:measurement,last_measurement_id) WHERE alert_id=:id",params("at",now(),"measurement",measurement,"id",active.get().get("alert_id")));
    }
    private void create(UUID profile,UUID session,UUID rule,String type,UUID measurement,OffsetDateTime observed,Map<String,Object> snapshot) {
        UUID id=UUID.randomUUID();String encoded=null;
        try { if(snapshot!=null) encoded=json.writeValueAsString(snapshot); } catch(JsonProcessingException e) { throw new IllegalStateException(e); }
        db.update("INSERT INTO alert_events(alert_id,profile_id,rule_id,event_type,lifecycle_state,triggered_at,last_measurement_id,rule_snapshot,session_id,last_observed_at) VALUES (:id,:profile,:rule,:type,'ACTIVE',:now,:measurement,CAST(:snapshot AS jsonb),:session,:observed)",params("id",id,"profile",profile,"rule",rule,"type",type,"now",now(),"measurement",measurement,"snapshot",encoded,"session",session,"observed",observed));
        notifications.enqueue(id,profile);
    }
}
