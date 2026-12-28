package vn.familyhealth.realtime;

import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PreDestroy;
import org.springframework.stereotype.Component;
import org.springframework.web.socket.*;
import org.springframework.web.socket.adapter.NativeWebSocketSession;
import org.springframework.web.socket.handler.TextWebSocketHandler;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.shared.ApiException;

@Component
public class RealtimeHub extends TextWebSocketHandler {
    private final Map<String,WebSocketSession> sessions=new ConcurrentHashMap<>();private final RealtimeDelivery delivery;private final ObjectMapper json;
    public RealtimeHub(RealtimeDelivery delivery,ObjectMapper json) { this.delivery=delivery;this.json=json; }
    @Override public synchronized void afterConnectionEstablished(WebSocketSession session) throws Exception {
        var actor=(Actor)session.getAttributes().get("actor");
        if(sessions.size()>=500 || sessions.values().stream().filter(s->((Actor)s.getAttributes().get("actor")).userId().equals(actor.userId())).count()>=5) { session.close(new CloseStatus(1013,"Connection limit"));return; }
        session.setTextMessageSizeLimit(1024);session.setBinaryMessageSizeLimit(1024);
        if(session instanceof NativeWebSocketSession nativeSession) {
            var standard=nativeSession.getNativeSession(jakarta.websocket.Session.class);
            if(standard!=null) standard.getUserProperties().put("org.apache.tomcat.websocket.BLOCKING_SEND_TIMEOUT",2000L);
        }
        sessions.put(session.getId(),session);emit(session,"monitoring");
    }
    @Override protected void handleTextMessage(WebSocketSession session,TextMessage message) {
        try {
            var body=json.readTree(message.getPayload());
            if(body==null || body.size()!=1 || !body.path("type").asText().equals("ping")) { close(session,1003,"Unsupported message");return; }
            emit(session,"pong");
        } catch(java.io.IOException e) { close(session,1003,"Invalid JSON"); }
    }
    public void publish() { for(var session:sessions.values()) emit(session,"monitoring"); }
    private void emit(WebSocketSession session,String type) {
        synchronized(session) {
            if(!session.isOpen()) { sessions.remove(session.getId());return; }
            try { delivery.send(session,type); }
            catch(ApiException e) { close(session,e.status()==401?4401:4403,e.status()==401?"Session expired":"Profile access revoked"); }
            catch(Exception e) { close(session,1011,"Realtime unavailable"); }
        }
    }
    private void close(WebSocketSession session,int code,String message) { sessions.remove(session.getId());try { if(session.isOpen()) session.close(new CloseStatus(code,message)); } catch(java.io.IOException ignored) {} }
    @Override public void afterConnectionClosed(WebSocketSession session,CloseStatus status) { sessions.remove(session.getId()); }
    @Override public void handleTransportError(WebSocketSession session,Throwable error) { close(session,1011,"Transport error"); }
    @PreDestroy public void shutdown() { for(var session:sessions.values()) close(session,1001,"Server shutdown"); }
}
