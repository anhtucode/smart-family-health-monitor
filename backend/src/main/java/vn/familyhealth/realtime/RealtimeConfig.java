package vn.familyhealth.realtime;

import org.springframework.context.annotation.Configuration;
import org.springframework.web.socket.config.annotation.*;

@Configuration @EnableWebSocket
public class RealtimeConfig implements WebSocketConfigurer {
    private final RealtimeHub hub;private final RealtimeHandshake handshake;
    public RealtimeConfig(RealtimeHub hub,RealtimeHandshake handshake) { this.hub=hub;this.handshake=handshake; }
    @Override public void registerWebSocketHandlers(WebSocketHandlerRegistry registry) { registry.addHandler(hub,"/ws/profiles/*").addInterceptors(handshake); }
}
