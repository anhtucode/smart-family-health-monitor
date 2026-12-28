package vn.familyhealth;

import java.io.*;
import java.net.*;
import java.net.http.*;
import java.nio.file.*;
import java.security.*;
import java.security.cert.CertificateFactory;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.*;
import com.fasterxml.jackson.databind.*;
import io.zonky.test.db.postgres.embedded.EmbeddedPostgres;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.*;
import org.springframework.test.annotation.DirtiesContext;
import vn.familyhealth.device.*;
import vn.familyhealth.realtime.RealtimeHub;
import vn.familyhealth.simulator.DeviceSimulator;
import vn.familyhealth.shared.Db;
import static org.assertj.core.api.Assertions.*;
import static org.awaitility.Awaitility.await;
import static vn.familyhealth.shared.Db.params;

/** Actual HTTPS/WSS server, trusted test CA, native PostgreSQL and MQTT/TLS simulator. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT) @ActiveProfiles("test")
@DirtiesContext(classMode=DirtiesContext.ClassMode.AFTER_CLASS)
class RealtimeIntegrationTest {
    static final EmbeddedPostgres PG=startPostgres();static final TlsMqttFixture MQTT=new TlsMqttFixture();
    static EmbeddedPostgres startPostgres() { try { return EmbeddedPostgres.builder().setPort(0).start(); } catch(IOException e) { throw new UncheckedIOException(e); } }
    @DynamicPropertySource static void properties(DynamicPropertyRegistry p) {
        p.add("spring.datasource.url",()->PG.getJdbcUrl("postgres","postgres"));p.add("spring.datasource.username",()->"postgres");p.add("spring.datasource.password",()->"");p.add("spring.datasource.driver-class-name",()->"org.postgresql.Driver");
        p.add("spring.flyway.locations",()->"classpath:db/migration/identity,classpath:db/migration/monitoring,classpath:db/migration/alerts,classpath:db/migration/postgresql");
        p.add("server.ssl.enabled",()->true);p.add("server.ssl.key-store",()->MQTT.keyStore.toUri().toString());p.add("server.ssl.key-store-type",()->"JKS");p.add("server.ssl.key-store-password",()->MQTT.keyStorePassword);p.add("server.ssl.key-alias",()->"broker");
        p.add("app.mqtt.enabled",()->true);p.add("app.mqtt.uri",MQTT::uri);p.add("app.mqtt.username",()->"backend-service");p.add("app.mqtt.password",()->MQTT.backendPassword);p.add("app.mqtt.ca-file",()->MQTT.certificate.toString());
        p.add("app.storage.raw-root",()->"target/raw-wss-test");
    }
    @LocalServerPort int port;
    @Autowired ObjectMapper json;@Autowired Db db;@Autowired DeviceService devices;@Autowired DeviceCommandService commands;@Autowired RealtimeHub hub;
    HttpClient client;final List<WebSocket> sockets=new ArrayList<>();
    @BeforeEach void client() throws Exception {
        var store=KeyStore.getInstance(KeyStore.getDefaultType());store.load(null,null);
        try(var input=Files.newInputStream(MQTT.certificate)) { store.setCertificateEntry("local-test",CertificateFactory.getInstance("X.509").generateCertificate(input)); }
        var tm=TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm());tm.init(store);var ssl=SSLContext.getInstance("TLS");ssl.init(null,tm.getTrustManagers(),null);
        client=HttpClient.newBuilder().sslContext(ssl).connectTimeout(Duration.ofSeconds(5)).followRedirects(HttpClient.Redirect.NEVER).build();
    }
    @AfterEach void closeSockets() { for(var socket:sockets) try { if(!socket.isOutputClosed()) socket.sendClose(1000,"Test complete").get(2,TimeUnit.SECONDS); } catch(Exception e) { socket.abort(); } }
    @AfterAll static void closeInfrastructure() throws IOException { MQTT.close();PG.close(); }
    record User(UUID id,String email,String token) {}
    JsonNode call(String method,String path,String token,Object body,int status) throws Exception {
        var request=HttpRequest.newBuilder(URI.create("https://localhost:"+port+path)).timeout(Duration.ofSeconds(15));if(token!=null) request.header("Authorization","Bearer "+token);
        if(body!=null) request.header("Content-Type","application/json");request.method(method,body==null?HttpRequest.BodyPublishers.noBody():HttpRequest.BodyPublishers.ofByteArray(json.writeValueAsBytes(body)));
        var response=client.send(request.build(),HttpResponse.BodyHandlers.ofByteArray());assertThat(response.statusCode()).as("HTTPS %s %s",method,path).isEqualTo(status);return response.body().length==0?json.nullNode():json.readTree(response.body());
    }
    User user() throws Exception {
        String email=UUID.randomUUID()+"@example.test",password="Test-Only-Password-42!";
        var registered=call("POST","/api/auth/register",null,Map.of("email",email,"password",password,"displayName","WSS Test"),201);
        var loggedIn=call("POST","/api/auth/login",null,Map.of("email",email,"password",password),200);return new User(UUID.fromString(registered.get("user_id").asText()),email,loggedIn.get("access_token").asText());
    }
    UUID profile(User u) throws Exception { return UUID.fromString(call("POST","/api/profiles",u.token(),Map.of("fullName","Synthetic profile"),201).get("profile_id").asText()); }
    void grant(User owner,UUID profile,User viewer) throws Exception { call("PUT","/api/profiles/"+profile+"/grants",owner.token(),Map.of("viewerEmail",viewer.email(),"canViewHealth",true,"canReceiveAlert",false,"canManageAlert",false,"canManageProfile",false,"canManageDevice",false),200); }
    static class Listener implements WebSocket.Listener {
        final BlockingQueue<String> frames=new LinkedBlockingQueue<>();final CompletableFuture<Integer> closed=new CompletableFuture<>();final StringBuilder pending=new StringBuilder();
        @Override public void onOpen(WebSocket socket) { socket.request(1); }
        @Override public CompletionStage<?> onText(WebSocket socket,CharSequence text,boolean last) { pending.append(text);if(last) { frames.add(pending.toString());pending.setLength(0); }socket.request(1);return CompletableFuture.completedFuture(null); }
        @Override public CompletionStage<?> onClose(WebSocket socket,int status,String reason) { closed.complete(status);return CompletableFuture.completedFuture(null); }
        @Override public void onError(WebSocket socket,Throwable error) { closed.completeExceptionally(error); }
        String frame() throws Exception { String text=frames.poll(10,TimeUnit.SECONDS);assertThat(text).as("WSS frame").isNotNull();return text; }
    }
    WebSocket open(UUID profile,String token,Listener listener) throws Exception {
        var builder=client.newWebSocketBuilder().connectTimeout(Duration.ofSeconds(5));if(token!=null) builder.header("Authorization","Bearer "+token);
        var socket=builder.buildAsync(URI.create("wss://localhost:"+port+"/ws/profiles/"+profile),listener).get(10,TimeUnit.SECONDS);sockets.add(socket);return socket;
    }
    void rejected(UUID profile,String token,String query,String origin,int expected) {
        var builder=client.newWebSocketBuilder().connectTimeout(Duration.ofSeconds(5));if(token!=null) builder.header("Authorization","Bearer "+token);if(origin!=null) builder.header("Origin",origin);
        try { var socket=builder.buildAsync(URI.create("wss://localhost:"+port+"/ws/profiles/"+profile+query),new Listener()).get(10,TimeUnit.SECONDS);socket.abort();fail("Unauthorized handshake should fail"); }
        catch(ExecutionException e) { assertThat(e.getCause()).isInstanceOf(WebSocketHandshakeException.class);assertThat(((WebSocketHandshakeException)e.getCause()).getResponse().statusCode()).isEqualTo(expected); }
        catch(Exception e) { throw new AssertionError(e); }
    }
    @Test void handshakeRequiresBearerAndExactProfilePermissionWithoutUrlTokens() throws Exception {
        var owner=user();var other=user();UUID p=profile(owner);rejected(p,null,"",null,401);rejected(p,other.token(),"",null,403);rejected(p,owner.token(),"?access_token=ignored",null,400);rejected(p,owner.token(),"","https://untrusted.example",403);
        var listener=new Listener();open(p,owner.token(),listener);var frame=json.readTree(listener.frame());assertThat(frame.get("type").asText()).isEqualTo("monitoring");assertThat(frame.get("data").get("data_state").asText()).isEqualTo("UNASSIGNED");
    }
    @Test void revocationClosesAnAlreadyOpenStreamWithoutAnotherHealthFrame() throws Exception {
        var owner=user();var viewer=user();UUID p=profile(owner);grant(owner,p,viewer);var listener=new Listener();open(p,viewer.token(),listener);listener.frame();
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);hub.publish();assertThat(listener.closed.get(10,TimeUnit.SECONDS)).isEqualTo(4403);assertThat(listener.frames.poll(200,TimeUnit.MILLISECONDS)).isNull();
    }
    @Test void logoutClosesAnAlreadyOpenStream() throws Exception {
        var u=user();UUID p=profile(u);var listener=new Listener();open(p,u.token(),listener);listener.frame();call("POST","/api/auth/logout",u.token(),null,204);hub.publish();assertThat(listener.closed.get(10,TimeUnit.SECONDS)).isEqualTo(4401);assertThat(listener.frames).isEmpty();
    }
    @Test void expiryIsRecheckedWhileTheSocketStaysConnected() throws Exception {
        var u=user();UUID p=profile(u);var listener=new Listener();open(p,u.token(),listener);listener.frame();db.update("UPDATE auth_sessions SET expires_at=:past WHERE user_id=:user",params("past",OffsetDateTime.now().minusMinutes(1),"user",u.id()));hub.publish();assertThat(listener.closed.get(10,TimeUnit.SECONDS)).isEqualTo(4401);
    }
    @Test void framesCannotChangeProfileAndPingsStillCheckAuthorization() throws Exception {
        var u=user();UUID p=profile(u);var listener=new Listener();var socket=open(p,u.token(),listener);listener.frame();socket.sendText("{\"type\":\"ping\"}",true).get(5,TimeUnit.SECONDS);assertThat(json.readTree(listener.frame()).get("type").asText()).isEqualTo("pong");
        socket.sendText("{\"type\":\"subscribe\",\"profile_id\":\""+UUID.randomUUID()+"\"}",true).get(5,TimeUnit.SECONDS);assertThat(listener.closed.get(10,TimeUnit.SECONDS)).isEqualTo(1003);
    }
    @Test void accountConnectionLimitBoundsTheNumberOfStreams() throws Exception {
        var u=user();UUID p=profile(u);for(int i=0;i<5;i++) { var l=new Listener();open(p,u.token(),l);l.frame(); }var extra=new Listener();open(p,u.token(),extra);assertThat(extra.closed.get(10,TimeUnit.SECONDS)).isEqualTo(1013);
    }
    @Test void simulatorDataCrossesMqttTlsDatabaseAndWssWithTheRestContract() throws Exception {
        var u=user();UUID p=profile(u);var enrollment=devices.provision("WSS-SIM-"+UUID.randomUUID());UUID d=(UUID)enrollment.get("device_id");
        call("POST","/api/devices/claim",u.token(),Map.of("token",enrollment.get("enrollment_token")),200);call("POST","/api/devices/"+d+"/assignments",u.token(),Map.of("profileId",p),201);MQTT.credentials.put(d.toString(),enrollment.get("mqtt_password").toString());
        try(var simulator=new DeviceSimulator(new DeviceSimulator.Config(MQTT.uri(),d,enrollment.get("mqtt_password").toString(),MQTT.certificate.toString()))) {
            simulator.start();await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/profiles/"+p+"/monitoring",u.token(),null,200).get("connection_state").asText()).isEqualTo("ONLINE"));
            call("POST","/api/profiles/"+p+"/monitoring/start",u.token(),null,202);commands.dispatch();
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/profiles/"+p+"/measurements/latest",u.token(),null,200).get("data_state").asText()).isEqualTo("CURRENT"));
            var listener=new Listener();open(p,u.token(),listener);var frame=json.readTree(listener.frame());assertThat(frame.get("data").get("data_state").asText()).isEqualTo("CURRENT");assertThat(frame.get("data").get("live_measurement").get("heart_rate").asDouble()).isGreaterThan(0);assertThat(frame.toString()).doesNotContain("payload_hash","credential_hash","mqtt_password");
        }
    }
}
