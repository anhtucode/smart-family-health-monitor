package vn.familyhealth.notification;

import java.util.*;
import org.springframework.stereotype.Component;

@Component
public class ProviderPushGateway implements PushGateway {
    private final FcmTransport fcm;private final WnsTransport wns;
    public ProviderPushGateway(FcmTransport fcm,WnsTransport wns) { this.fcm=fcm;this.wns=wns; }
    @Override public void prepare() { fcm.prepare();wns.prepare(); }
    @Override public Result send(String platform,String endpoint,Map<String,String> ids) {
        if(!ids.keySet().equals(Set.of("notification_id","alert_id"))) throw new IllegalArgumentException("Push payload may contain notification identifiers only");
        ids.values().forEach(UUID::fromString);
        return switch(platform) { case "ANDROID" -> fcm.send(endpoint,ids);case "WINDOWS" -> wns.send(endpoint,ids);default -> Result.of(Outcome.REJECTED,"UNSUPPORTED_PLATFORM"); };
    }
}
