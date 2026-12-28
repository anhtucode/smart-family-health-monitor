package vn.familyhealth.notification;

import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import java.util.function.Function;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.*;
import org.springframework.stereotype.Component;
import vn.familyhealth.auth.Tokens;
import static vn.familyhealth.notification.PushGateway.*;

@Component
public class WnsTransport {
    private final boolean enabled;private final String tenant,appId,secret;private final HttpClient client;private final ObjectMapper json;private final Clock clock;
    private final URI tokenEndpoint;private final Function<String,URI> channel;
    private volatile String access;private volatile Instant expires=Instant.EPOCH;
    @Autowired public WnsTransport(@Value("${app.push.wns.enabled:false}") boolean enabled,@Value("${app.push.wns.tenant-id:}") String tenant,
        @Value("${app.push.wns.app-id:}") String appId,@Value("${app.push.wns.client-secret:}") String secret,ObjectMapper json,Clock clock) {
        this.enabled=enabled;this.tenant=tenant;this.appId=appId;this.secret=secret;this.json=json;this.clock=clock;this.client=PushHttp.client();
        if(enabled && (!uuid(tenant) || !uuid(appId) || secret.isBlank())) throw new IllegalArgumentException("WNS requires tenant UUID, application UUID and client secret");
        this.tokenEndpoint=enabled?URI.create("https://login.microsoftonline.com/"+tenant+"/oauth2/v2.0/token"):null;this.channel=PushGateway::validateWindowsChannel;
    }
    WnsTransport(HttpClient client,ObjectMapper json,Clock clock,URI tokenEndpoint,Function<String,URI> channel) { this.enabled=true;this.tenant="test";this.appId="test-app";this.secret="test-secret";this.client=client;this.json=json;this.clock=clock;this.tokenEndpoint=tokenEndpoint;this.channel=channel; }
    private static boolean uuid(String value) { try { return UUID.fromString(value).toString().equalsIgnoreCase(value); } catch(IllegalArgumentException e) { return false; } }
    private String form(String value) { return URLEncoder.encode(value,StandardCharsets.UTF_8); }
    public synchronized void prepare() {
        if(!enabled || (access!=null && expires.isAfter(clock.instant().plusSeconds(60)))) return;
        try {
            String body="grant_type=client_credentials&client_id="+form(appId)+"&client_secret="+form(secret)+"&scope="+form("https://wns.windows.com/.default");
            var request=HttpRequest.newBuilder(tokenEndpoint).timeout(Duration.ofSeconds(8)).header("Content-Type","application/x-www-form-urlencoded").POST(HttpRequest.BodyPublishers.ofString(body)).build();
            var response=PushHttp.send(client,request);var value=json.readTree(response.body());
            long seconds=value==null?0:value.path("expires_in").asLong();String token=value==null?"":value.path("access_token").asText();
            if(response.status()!=200 || seconds<=60 || token.isBlank()) { access=null;return; }
            access=token;expires=clock.instant().plusSeconds(Math.min(86400,seconds));
        } catch(InterruptedException e) { Thread.currentThread().interrupt();access=null; } catch(Exception e) { access=null; }
    }
    public Result send(String uri,Map<String,String> ids) {
        if(!enabled) return Result.of(Outcome.UNCONFIGURED,"WNS_DISABLED");
        if(access==null || !expires.isAfter(clock.instant().plusSeconds(10))) return Result.of(Outcome.RETRY,"WNS_AUTH_UNAVAILABLE");
        try {
            URI destination=channel.apply(uri);
            String launch="notification_id="+ids.get("notification_id")+"&amp;alert_id="+ids.get("alert_id");
            String xml="<toast launch=\""+launch+"\"><visual><binding template=\"ToastGeneric\"><text>Smart Family Health</text><text>Bạn có một thông báo mới. Mở ứng dụng để xem.</text></binding></visual></toast>";
            var request=HttpRequest.newBuilder(destination).timeout(Duration.ofSeconds(8)).header("Authorization","Bearer "+access).header("Content-Type","text/xml; charset=UTF-8").header("X-WNS-Type","wns/toast").header("X-WNS-TTL","300").header("X-WNS-Tag",Tokens.hash(ids.get("notification_id")).substring(0,16)).POST(HttpRequest.BodyPublishers.ofString(xml,StandardCharsets.UTF_8)).build();
            var response=PushHttp.send(client,request);
            if(response.status()==401) { access=null;return Result.of(Outcome.RETRY,"WNS_AUTH_EXPIRED"); }
            if(response.status()==404 || response.status()==410) return Result.of(Outcome.UNREGISTERED,"WNS_CHANNEL_EXPIRED");
            if(response.status()==429 || response.status()>=500) return Result.of(Outcome.RETRY,"WNS_TEMPORARY");
            if(response.status()==200 && response.headers().firstValue("X-WNS-NotificationStatus").orElse("received").equalsIgnoreCase("received")) return new Result(Outcome.ACCEPTED,"WNS_ACCEPTED",response.headers().firstValue("X-WNS-Msg-ID").orElse(null));
            return Result.of(Outcome.REJECTED,"WNS_REJECTED");
        } catch(InterruptedException e) { Thread.currentThread().interrupt();return Result.of(Outcome.RETRY,"WNS_INTERRUPTED"); }
        catch(Exception e) { return Result.of(Outcome.RETRY,"WNS_UNAVAILABLE"); }
    }
}
