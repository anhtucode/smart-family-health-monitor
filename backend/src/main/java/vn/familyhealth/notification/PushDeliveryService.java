package vn.familyhealth.notification;

import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.RECEIVE_ALERT;

@Service
public class PushDeliveryService {
    private final Db db;private final PermissionService permissions;private final PushGateway gateway;private final Clock clock;
    public PushDeliveryService(Db db,PermissionService permissions,PushGateway gateway,Clock clock) { this.db=db;this.permissions=permissions;this.gateway=gateway;this.clock=clock; }
    public List<UUID> due() { return db.rows("SELECT delivery_id FROM push_deliveries WHERE state='PENDING' AND next_attempt_at<=:now ORDER BY next_attempt_at,delivery_id LIMIT 100",params("now",Times.now(clock))).stream().map(r->Db.uuid(r,"delivery_id")).toList(); }
    @Transactional
    public void deliver(UUID id) {
        var hint=db.one("SELECT e.profile_id FROM push_deliveries d JOIN notifications n ON n.notification_id=d.notification_id JOIN alert_events e ON e.alert_id=n.alert_id WHERE d.delivery_id=:id",params("id",id));if(hint.isEmpty()) return;
        UUID profile=Db.uuid(hint.get(),"profile_id");
        // Grant changes use the same profile lock. Bounded provider calls serialize with revocation.
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        var d=db.required("SELECT d.*,n.recipient_user_id,n.alert_id,p.platform,p.endpoint_or_token,p.active,p.user_id AS endpoint_user,p.auth_session_id FROM push_deliveries d JOIN notifications n ON n.notification_id=d.notification_id JOIN push_endpoints p ON p.endpoint_id=d.endpoint_id WHERE d.delivery_id=:id FOR UPDATE OF d,p",params("id",id));
        if(!"PENDING".equals(d.get("state")) || Times.read(d.get("next_attempt_at")).isAfter(Times.now(clock))) return;
        UUID user=Db.uuid(d,"recipient_user_id");
        boolean sessionValid=d.get("auth_session_id")!=null && db.exists("SELECT session_id FROM auth_sessions WHERE session_id=:id AND user_id=:user AND revoked_at IS NULL AND expires_at>:now",params("id",d.get("auth_session_id"),"user",user,"now",Times.now(clock)));
        if(!permissions.allows(user,profile,RECEIVE_ALERT) || !Boolean.TRUE.equals(d.get("active")) || !user.equals(d.get("endpoint_user")) || !sessionValid) {
            db.update("UPDATE push_deliveries SET state='CANCELLED',error_code='ACCESS_OR_ENDPOINT_REVOKED' WHERE delivery_id=:id",params("id",id));summarize(Db.uuid(d,"notification_id"));return;
        }
        int attempts=((Number)d.get("attempt_count")).intValue()+1;
        PushGateway.Result result;
        try { result=gateway.send(d.get("platform").toString(),d.get("endpoint_or_token").toString(),Map.of("notification_id",d.get("notification_id").toString(),"alert_id",d.get("alert_id").toString())); }
        catch(RuntimeException e) { result=PushGateway.Result.of(PushGateway.Outcome.RETRY,"PROVIDER_UNAVAILABLE"); }
        String state=switch(result.outcome()) {
            case ACCEPTED -> "SENT";
            case RETRY -> attempts<5?"PENDING":"FAILED";
            case UNCONFIGURED -> "UNCONFIGURED";
            case REJECTED,UNREGISTERED -> "FAILED";
        };
        if(result.outcome()==PushGateway.Outcome.UNREGISTERED) db.update("UPDATE push_endpoints SET active=FALSE WHERE endpoint_id=:id",params("id",d.get("endpoint_id")));
        db.update("UPDATE push_deliveries SET state=:state,attempt_count=:attempts,last_attempt_at=:now,next_attempt_at=:next,error_code=:code,provider_message_id=:message WHERE delivery_id=:id",params("state",state,"attempts",attempts,"now",Times.now(clock),"next",Times.now(clock).plusSeconds(Math.min(300,1L<<attempts)),"code",result.code(),"message",result.messageId(),"id",id));
        summarize(Db.uuid(d,"notification_id"));
    }
    private void summarize(UUID notification) {
        var states=db.rows("SELECT state FROM push_deliveries WHERE notification_id=:id",params("id",notification)).stream().map(r->r.get("state").toString()).toList();
        String state=states.contains("PENDING")?"PENDING":states.contains("SENT")?"SENT":states.contains("FAILED")?"FAILED":states.contains("UNCONFIGURED")?"UNCONFIGURED":"CANCELLED";
        db.update("UPDATE notifications SET delivery_state=:state WHERE notification_id=:id",params("state",state,"id",notification));
    }
}
