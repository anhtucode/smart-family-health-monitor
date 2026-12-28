package vn.familyhealth.notification;

import java.net.URI;
import java.util.Map;
import vn.familyhealth.shared.ApiException;

public interface PushGateway {
    enum Outcome { ACCEPTED,RETRY,REJECTED,UNREGISTERED,UNCONFIGURED }
    record Result(Outcome outcome,String code,String messageId) {
        public static Result of(Outcome outcome,String code) { return new Result(outcome,code,null); }
    }
    Result send(String platform,String endpoint,Map<String,String> identifiers);
    default void prepare() {}
    static URI validateWindowsChannel(String channel) {
        try {
            URI uri=URI.create(channel);String host=uri.getHost();
            if(!"https".equalsIgnoreCase(uri.getScheme()) || host==null || !host.toLowerCase(java.util.Locale.ROOT).endsWith(".notify.windows.com") || uri.getUserInfo()!=null || uri.getFragment()!=null || (uri.getPort()!=-1 && uri.getPort()!=443)) throw new IllegalArgumentException();
            return uri;
        } catch(IllegalArgumentException e) { throw ApiException.bad("WNS channel phải là HTTPS thuộc notify.windows.com."); }
    }
}
