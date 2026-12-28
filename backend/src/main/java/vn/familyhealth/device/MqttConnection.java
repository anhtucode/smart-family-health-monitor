package vn.familyhealth.device;

import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.security.cert.CertificateFactory;
import java.util.*;
import javax.net.ssl.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.eclipse.paho.client.mqttv3.*;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import org.slf4j.*;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.SmartLifecycle;
import org.springframework.stereotype.Component;
import vn.familyhealth.shared.ApiException;

/** Topic identity is trustworthy only when the broker enforces the supplied ACL. */
@Component
public class MqttConnection implements CommandGateway,SmartLifecycle {
    private static final Logger LOG=LoggerFactory.getLogger(MqttConnection.class);
    private final boolean enabled;private final String uri,user,password,clientId,caFile;
    private final ObjectProvider<DeviceMessageRouter> router;private final ObjectMapper json;
    private MqttClient client;private volatile boolean running,subscribed;
    public MqttConnection(@Value("${app.mqtt.enabled:false}") boolean enabled,
                          @Value("${app.mqtt.uri:ssl://localhost:8883}") String uri,
                          @Value("${app.mqtt.username:}") String user,@Value("${app.mqtt.password:}") String password,
                          @Value("${app.mqtt.client-id:family-health-backend}") String clientId,
                          @Value("${app.mqtt.ca-file:}") String caFile,ObjectProvider<DeviceMessageRouter> router,ObjectMapper json) {
        this.enabled=enabled;this.uri=uri;this.user=user;this.password=password;this.clientId=clientId;this.caFile=caFile;this.router=router;this.json=json;
    }
    @Override public synchronized void start() {
        if(!enabled || running) return;
        if(!uri.startsWith("ssl://") || user.isBlank() || password.isBlank()) throw new IllegalArgumentException("MQTT requires TLS and dedicated backend credentials");
        try {
            client=new MqttClient(uri,clientId,new MemoryPersistence());client.setTimeToWait(5000);
            client.setCallback(new MqttCallbackExtended() {
                @Override public void connectComplete(boolean reconnect,String serverURI) { subscribed=false; }
                @Override public void connectionLost(Throwable cause) { subscribed=false;LOG.warn("MQTT disconnected"); }
                @Override public void deliveryComplete(IMqttDeliveryToken token) {}
                @Override public void messageArrived(String topic,MqttMessage message) throws Exception {
                    try { router.getObject().accept(topic,message.getPayload(),message.isRetained()); }
                    catch(ApiException e) {
                        if(e.status()>=500) throw e;
                        LOG.warn("Rejected device message: code={}",e.code());
                    }
                    // Infrastructure failures propagate: Paho disconnects without acknowledging QoS1.
                }
            });
            running=true;ensureConnected();
        } catch(MqttException e) { throw new IllegalStateException("Cannot initialize MQTT client",e); }
    }
    public synchronized void ensureConnected() {
        if(!running) return;
        try {
            if(!client.isConnected()) {
                var options=new MqttConnectOptions();options.setUserName(user);options.setPassword(password.toCharArray());
                options.setConnectionTimeout(5);options.setKeepAliveInterval(15);options.setCleanSession(false);
                options.setHttpsHostnameVerificationEnabled(true);options.setSocketFactory(trust(caFile));
                client.connect(options);
            }
            if(!subscribed) {
                client.subscribe(new String[]{"devices/+/status","devices/+/events","devices/+/telemetry/measurements","devices/+/telemetry/ppg-chunks"},new int[]{1,1,1,1});subscribed=true;
            }
        } catch(Exception e) { LOG.warn("MQTT unavailable; will retry with TLS verification"); }
    }
    public static SSLSocketFactory trust(String caFile) throws Exception {
        if(caFile.isBlank()) return (SSLSocketFactory)SSLSocketFactory.getDefault();
        KeyStore store=KeyStore.getInstance(KeyStore.getDefaultType());store.load(null,null);
        try(var input=Files.newInputStream(Path.of(caFile))) {
            int n=0;for(var cert:CertificateFactory.getInstance("X.509").generateCertificates(input)) store.setCertificateEntry("ca-"+(n++),cert);
            if(n==0) throw new IllegalArgumentException("Empty CA certificate file");
        }
        var tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());tm.init(store);
        var context=SSLContext.getInstance("TLS");context.init(null,tm.getTrustManagers(),null);return context.getSocketFactory();
    }
    @Override public boolean connected() { return running && subscribed && client!=null && client.isConnected(); }
    @Override public void publish(UUID device,Map<String,Object> command) throws Exception {
        if(!connected()) throw new IOException("MQTT unavailable");
        client.publish("devices/"+device+"/commands",json.writeValueAsBytes(command),1,false);
    }
    @Override public synchronized void stop() {
        running=false;subscribed=false;
        if(client!=null) try { if(client.isConnected()) client.disconnect(1000);client.close(); } catch(MqttException e) { LOG.warn("MQTT close failed"); }
    }
    @Override public boolean isRunning() { return running; }
    @Override public boolean isAutoStartup() { return enabled; }
}
