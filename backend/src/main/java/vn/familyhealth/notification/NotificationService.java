package vn.familyhealth.notification;

import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.*;
import vn.familyhealth.auth.*;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.RECEIVE_ALERT;

@Service
public class NotificationService {
    private final Db db;private final PermissionService permissions;private final Clock clock;
    public NotificationService(Db db,PermissionService permissions,Clock clock) { this.db=db;this.permissions=permissions;this.clock=clock; }
    private static final String ACCESS="(EXISTS(SELECT 1 FROM profile_manager_grants g WHERE g.profile_id=e.profile_id AND g.manager_user_id=:user AND g.status='ACTIVE') OR EXISTS(SELECT 1 FROM profile_access_grants g WHERE g.profile_id=e.profile_id AND g.viewer_user_id=:user AND g.status='ACTIVE' AND g.can_receive_alert))";
    private static final String FIELDS="n.notification_id,n.alert_id,e.profile_id,e.event_type,e.lifecycle_state,n.created_at,n.read_at,n.acknowledged_at,n.delivery_state";
    @Transactional(propagation=Propagation.MANDATORY)
    public void enqueue(UUID alert,UUID profile) {
        var recipients=db.rows("SELECT manager_user_id AS user_id FROM profile_manager_grants WHERE profile_id=:profile AND status='ACTIVE' UNION SELECT viewer_user_id AS user_id FROM profile_access_grants WHERE profile_id=:profile AND status='ACTIVE' AND can_receive_alert",params("profile",profile));
        for(var recipient:recipients) {
            UUID user=Db.uuid(recipient,"user_id"),id=UUID.randomUUID();
            db.update("INSERT INTO notifications(notification_id,alert_id,recipient_user_id,created_at) VALUES (:id,:alert,:user,:now)",params("id",id,"alert",alert,"user",user,"now",Times.now(clock)));
            var endpoints=db.rows("SELECT p.endpoint_id FROM push_endpoints p JOIN auth_sessions s ON s.session_id=p.auth_session_id WHERE p.user_id=:user AND s.user_id=:user AND p.active AND s.revoked_at IS NULL AND s.expires_at>:now",params("user",user,"now",Times.now(clock)));
            for(var endpoint:endpoints) db.update("INSERT INTO push_deliveries(delivery_id,notification_id,endpoint_id,next_attempt_at) VALUES (:id,:notification,:endpoint,:now)",params("id",UUID.randomUUID(),"notification",id,"endpoint",endpoint.get("endpoint_id"),"now",Times.now(clock)));
            if(endpoints.isEmpty()) db.update("UPDATE notifications SET delivery_state='NO_ENDPOINT' WHERE notification_id=:id",params("id",id));
        }
    }
    public Map<String,Object> list(Actor a,boolean unread,int limit,OffsetDateTime beforeTime,UUID beforeId) {
        if(limit<1 || limit>200 || (beforeTime==null)!=(beforeId==null)) throw ApiException.bad("Limit 1–200 và cursor cần đủ thời gian/ID.");
        String cursor=beforeTime==null?"":" AND (n.created_at<:time OR (n.created_at=:time AND n.notification_id<:id))";
        var rows=db.rows("SELECT "+FIELDS+" FROM notifications n JOIN alert_events e ON e.alert_id=n.alert_id WHERE n.recipient_user_id=:user AND "+ACCESS+(unread?" AND n.read_at IS NULL":"")+cursor+" ORDER BY n.created_at DESC,n.notification_id DESC LIMIT :limit",params("user",a.userId(),"time",beforeTime,"id",beforeId,"limit",limit+1));
        boolean more=rows.size()>limit;var items=rows.stream().limit(limit).toList();var result=new LinkedHashMap<String,Object>();
        result.put("items",items);result.put("has_more",more);result.put("next_cursor",more?Map.of("beforeTime",items.getLast().get("created_at"),"beforeId",items.getLast().get("notification_id")):null);return result;
    }
    public Map<String,Object> get(Actor a,UUID id) {
        var row=db.required("SELECT "+FIELDS+" FROM notifications n JOIN alert_events e ON e.alert_id=n.alert_id WHERE n.notification_id=:id AND n.recipient_user_id=:user",params("id",id,"user",a.userId()));
        permissions.require(a.userId(),Db.uuid(row,"profile_id"),RECEIVE_ALERT);return row;
    }
    @Transactional
    public Map<String,Object> mark(Actor a,UUID id,boolean acknowledge) {
        var first=get(a,id);UUID profile=Db.uuid(first,"profile_id");
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        permissions.require(a.userId(),profile,RECEIVE_ALERT);
        db.update("UPDATE notifications SET read_at=COALESCE(read_at,:now)"+(acknowledge?",acknowledged_at=COALESCE(acknowledged_at,:now)":"")+" WHERE notification_id=:id AND recipient_user_id=:user",params("now",Times.now(clock),"id",id,"user",a.userId()));return get(a,id);
    }
    @Transactional
    public Map<String,Object> registerEndpoint(Actor a,String platform,String token) {
        if(token==null || token.length()<20 || token.length()>4096 || !token.equals(token.trim()) || token.chars().anyMatch(Character::isISOControl)) throw ApiException.bad("Endpoint không hợp lệ.");
        if(platform.equals("WINDOWS")) PushGateway.validateWindowsChannel(token);
        else if(!platform.equals("ANDROID")) throw ApiException.bad("Nền tảng không hợp lệ.");
        String hash=Tokens.hash(token);UUID id=UUID.randomUUID();
        // A token moving between signed-in accounts is owned only by the latest registration.
        db.update("INSERT INTO push_endpoints(endpoint_id,user_id,endpoint_or_token,endpoint_hash,platform,active,auth_session_id,updated_at) VALUES (:id,:user,:token,:hash,:platform,TRUE,:session,:now) ON CONFLICT(platform,endpoint_hash) WHERE endpoint_hash IS NOT NULL DO UPDATE SET user_id=EXCLUDED.user_id,auth_session_id=EXCLUDED.auth_session_id,active=TRUE,updated_at=EXCLUDED.updated_at",params("id",id,"user",a.userId(),"token",token,"hash",hash,"platform",platform,"session",a.sessionId(),"now",Times.now(clock)));
        return db.required("SELECT endpoint_id,platform,active,updated_at FROM push_endpoints WHERE platform=:platform AND endpoint_hash=:hash AND user_id=:user",params("platform",platform,"hash",hash,"user",a.userId()));
    }
    public List<Map<String,Object>> endpoints(Actor a) { return db.rows("SELECT endpoint_id,platform,active,updated_at FROM push_endpoints WHERE user_id=:user ORDER BY updated_at DESC",params("user",a.userId())); }
    @Transactional public void removeEndpoint(Actor a,UUID id) {
        if(db.update("UPDATE push_endpoints SET active=FALSE,updated_at=:now WHERE endpoint_id=:id AND user_id=:user",params("now",Times.now(clock),"id",id,"user",a.userId()))==0) throw ApiException.missing();
    }
}
