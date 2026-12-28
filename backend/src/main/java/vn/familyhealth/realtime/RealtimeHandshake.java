package vn.familyhealth.realtime;

import java.util.*;
import org.springframework.http.*;
import org.springframework.http.server.*;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.*;
import org.springframework.web.socket.server.HandshakeInterceptor;
import vn.familyhealth.auth.*;
import vn.familyhealth.profile.PermissionService;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

@Component
public class RealtimeHandshake implements HandshakeInterceptor {
    private final PermissionService permissions;
    public RealtimeHandshake(PermissionService permissions) { this.permissions=permissions; }
    @Override public boolean beforeHandshake(ServerHttpRequest request,ServerHttpResponse response,WebSocketHandler handler,Map<String,Object> attrs) {
        if(request.getURI().getRawQuery()!=null) { response.setStatusCode(HttpStatus.BAD_REQUEST);return false; }
        if(!(request.getPrincipal() instanceof Authentication auth) || !(auth.getPrincipal() instanceof Actor actor)) { response.setStatusCode(HttpStatus.UNAUTHORIZED);return false; }
        final UUID profile;
        try { String path=request.getURI().getPath();profile=UUID.fromString(path.substring(path.lastIndexOf('/')+1)); }
        catch(IllegalArgumentException e) { response.setStatusCode(HttpStatus.BAD_REQUEST);return false; }
        if(!permissions.allows(actor.userId(),profile,VIEW_HEALTH)) { response.setStatusCode(HttpStatus.FORBIDDEN);return false; }
        attrs.put("actor",actor);attrs.put("profile",profile);return true;
    }
    @Override public void afterHandshake(ServerHttpRequest request,ServerHttpResponse response,WebSocketHandler handler,Exception error) {}
}
