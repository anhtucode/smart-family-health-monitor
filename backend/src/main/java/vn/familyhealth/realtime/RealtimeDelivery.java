package vn.familyhealth.realtime;

import java.io.IOException;
import java.time.Clock;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.socket.*;
import vn.familyhealth.auth.*;
import vn.familyhealth.device.MonitoringReadService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class RealtimeDelivery {
    private final Db db;private final AuthService auth;private final MonitoringReadService monitoring;private final ObjectMapper json;private final Clock clock;
    public RealtimeDelivery(Db db,AuthService auth,MonitoringReadService monitoring,ObjectMapper json,Clock clock) { this.db=db;this.auth=auth;this.monitoring=monitoring;this.json=json;this.clock=clock; }
    @Transactional
    public void send(WebSocketSession session,String type) throws IOException {
        var previous=(Actor)session.getAttributes().get("actor");var profile=(UUID)session.getAttributes().get("profile");
        // Profile grants and logout serialize with a frame; no health queue survives revocation.
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        if(!db.exists("SELECT session_id FROM auth_sessions WHERE session_id=:session AND user_id=:user AND revoked_at IS NULL AND expires_at>:now FOR SHARE",params("session",previous.sessionId(),"user",previous.userId(),"now",Times.now(clock)))) throw ApiException.unauthorized();
        Actor current=auth.currentSession(previous.userId(),previous.sessionId()).orElseThrow(ApiException::unauthorized);
        var data=monitoring.snapshot(current,profile); // Rechecks VIEW_HEALTH for every frame, including pongs.
        var message=new LinkedHashMap<String,Object>();message.put("type",type);message.put("profile_id",profile);message.put("server_time",Times.now(clock));
        if(type.equals("monitoring")) message.put("data",data);
        if(session.isOpen()) session.sendMessage(new TextMessage(json.writeValueAsString(message)));
    }
}
