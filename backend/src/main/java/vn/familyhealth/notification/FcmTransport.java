package vn.familyhealth.notification;

import java.net.*;
import java.net.http.*;
import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.function.Supplier;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.google.auth.oauth2.*;
import org.springframework.beans.factory.annotation.*;
import org.springframework.stereotype.Component;
import static vn.familyhealth.notification.PushGateway.*;

@Component
public class FcmTransport {
    private final boolean enabled;private final String file;private final HttpClient client;private final ObjectMapper json;private final Clock clock;
    private Supplier<AccessToken> tokens;private volatile AccessToken cached;private GoogleCredentials credentials;private URI endpoint;
    @Autowired public FcmTransport(@Value("${app.push.fcm.enabled:false}") boolean enabled,@Value("${app.push.fcm.service-account-file:}") String file,ObjectMapper json,Clock clock) {
        this.enabled=enabled;this.file=file;this.json=json;this.clock=clock;this.client=PushHttp.client();this.tokens=this::loadToken;
    }
    FcmTransport(HttpClient client,ObjectMapper json,Clock clock,Supplier<AccessToken> tokens,URI endpoint) { this.enabled=true;this.file="";this.client=client;this.json=json;this.clock=clock;this.tokens=tokens;this.endpoint=endpoint; }
    public synchronized void prepare() {
        if(!enabled) return;
        if(cached!=null && cached.getExpirationTime()!=null && cached.getExpirationTime().toInstant().isAfter(clock.instant().plusSeconds(60))) return;
        try { cached=tokens.get(); } catch(RuntimeException e) { cached=null; }
    }
    private AccessToken loadToken() {
        try {
            if(credentials==null) {
                if(file.isBlank()) return null;
                try(var input=Files.newInputStream(Path.of(file))) {
                    var service=ServiceAccountCredentials.fromStream(input);
                    if(!URI.create("https://oauth2.googleapis.com/token").equals(service.getTokenServerUri()) || service.getProjectId()==null || !service.getProjectId().matches("[a-z][a-z0-9-]{4,62}[a-z0-9]")) throw new IllegalArgumentException("Invalid FCM service account configuration");
                    credentials=service.createScoped(List.of("https://www.googleapis.com/auth/firebase.messaging"));
                    endpoint=URI.create("https://fcm.googleapis.com/v1/projects/"+service.getProjectId()+"/messages:send");
                }
            }
            credentials.refresh();return credentials.getAccessToken();
        } catch(java.io.IOException e) { throw new IllegalStateException("FCM credential refresh failed"); }
    }
    public Result send(String fid,Map<String,String> ids) {
        if(!enabled) return Result.of(Outcome.UNCONFIGURED,"FCM_DISABLED");
        AccessToken access=cached;
        if(access==null || access.getExpirationTime()==null || !access.getExpirationTime().toInstant().isAfter(clock.instant().plusSeconds(10))) return Result.of(Outcome.RETRY,"FCM_AUTH_UNAVAILABLE");
        try {
            var message=Map.of("message",Map.of("fid",fid,"data",ids,"notification",Map.of("title","Smart Family Health","body","Bạn có một thông báo mới. Mở ứng dụng để xem."),"android",Map.of("priority","HIGH","ttl","300s","notification",Map.of("tag",ids.get("notification_id")))));
            var request=HttpRequest.newBuilder(endpoint).timeout(Duration.ofSeconds(8)).header("Authorization","Bearer "+access.getTokenValue()).header("Content-Type","application/json; charset=UTF-8").POST(HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(message))).build();
            var response=PushHttp.send(client,request);
            if(response.status()==401) { cached=null;return Result.of(Outcome.RETRY,"FCM_AUTH_EXPIRED"); }
            if(response.status()==429 || response.status()>=500) return Result.of(Outcome.RETRY,"FCM_TEMPORARY");
            var body=json.readTree(response.body());
            if(response.status()>=200 && response.status()<300 && body!=null && !body.path("name").asText().isBlank()) return new Result(Outcome.ACCEPTED,"FCM_ACCEPTED",body.path("name").asText());
            if(body!=null) for(var detail:body.path("error").path("details")) if(detail.path("errorCode").asText().equals("UNREGISTERED")) return Result.of(Outcome.UNREGISTERED,"FCM_UNREGISTERED");
            return Result.of(response.status()<300?Outcome.RETRY:Outcome.REJECTED,"FCM_REJECTED");
        } catch(InterruptedException e) { Thread.currentThread().interrupt();return Result.of(Outcome.RETRY,"FCM_INTERRUPTED"); }
        catch(Exception e) { return Result.of(Outcome.RETRY,"FCM_UNAVAILABLE"); }
    }
}
