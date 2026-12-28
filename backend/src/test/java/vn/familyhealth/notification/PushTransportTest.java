package vn.familyhealth.notification;

import java.net.*;
import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import java.util.concurrent.atomic.*;
import com.fasterxml.jackson.databind.*;
import com.google.auth.oauth2.AccessToken;
import com.sun.net.httpserver.HttpServer;
import org.junit.jupiter.api.*;
import static org.assertj.core.api.Assertions.*;
import static vn.familyhealth.notification.PushGateway.*;

/** Wire-contract tests use loopback HTTP only; no Firebase/Azure account or real recipient. */
class PushTransportTest {
    private static final String FID="c"+"a".repeat(21);
    HttpServer server;URI base;final ObjectMapper json=new ObjectMapper().findAndRegisterModules();
    final Map<String,String> ids=Map.of("notification_id",UUID.randomUUID().toString(),"alert_id",UUID.randomUUID().toString());
    final AtomicInteger calls=new AtomicInteger(),status=new AtomicInteger(200),oauthCalls=new AtomicInteger();
    final AtomicReference<String> response=new AtomicReference<>("{\"name\":\"projects/test/messages/1\"}"),body=new AtomicReference<>(),authorization=new AtomicReference<>(),type=new AtomicReference<>(),form=new AtomicReference<>(),tag=new AtomicReference<>();
    @BeforeEach void start() throws Exception {
        server=HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(),0),0);base=URI.create("http://localhost:"+server.getAddress().getPort());
        server.createContext("/push",exchange->{
            calls.incrementAndGet();body.set(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8));authorization.set(exchange.getRequestHeaders().getFirst("Authorization"));type.set(exchange.getRequestHeaders().getFirst("X-WNS-Type"));tag.set(exchange.getRequestHeaders().getFirst("X-WNS-Tag"));
            byte[] bytes=response.get().getBytes(StandardCharsets.UTF_8);exchange.getResponseHeaders().set("X-WNS-NotificationStatus","received");exchange.sendResponseHeaders(status.get(),bytes.length);try(var stream=exchange.getResponseBody()) { stream.write(bytes); }
        });
        server.createContext("/oauth",exchange->{
            oauthCalls.incrementAndGet();form.set(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8));byte[] bytes="{\"access_token\":\"test-wns-access\",\"expires_in\":3600}".getBytes(StandardCharsets.UTF_8);exchange.sendResponseHeaders(200,bytes.length);try(var stream=exchange.getResponseBody()) { stream.write(bytes); }
        });server.start();
    }
    @AfterEach void stop() { server.stop(0); }
    FcmTransport fcm(AtomicInteger refreshes) {
        return new FcmTransport(PushHttp.client(),json,Clock.systemUTC(),()->{ refreshes.incrementAndGet();return new AccessToken("test-fcm-access",Date.from(Instant.now().plusSeconds(3600))); },base.resolve("/push"));
    }
    @Test void fcmUsesV1JsonAndCachedBearerWithoutSendingHealthValues() throws Exception {
        var refreshes=new AtomicInteger();var transport=fcm(refreshes);transport.prepare();transport.prepare();
        assertThat(transport.send(FID,ids).outcome()).isEqualTo(Outcome.ACCEPTED);assertThat(refreshes.get()).isEqualTo(1);assertThat(authorization.get()).isEqualTo("Bearer test-fcm-access");
        JsonNode message=json.readTree(body.get()).get("message");assertThat(message.get("data").size()).isEqualTo(2);assertThat(message.get("data").get("notification_id").asText()).isEqualTo(ids.get("notification_id"));assertThat(message.get("android").get("ttl").asText()).isEqualTo("300s");assertThat(body.get()).doesNotContain("heart_rate","spo2","profile_id","full_name");
        assertThat(message.get("fid").asText()).isEqualTo(FID);assertThat(message.has("token")).isFalse();
        assertThat(message.get("android").get("notification").get("tag").asText()).isEqualTo(ids.get("notification_id"));
        transport.send(FID,ids);assertThat(json.readTree(body.get()).path("message").path("android").path("notification").path("tag").asText()).isEqualTo(ids.get("notification_id"));
    }
    @Test void fcmClassifiesExpiryUnregisteredTransientAndMalformedResponses() {
        var refreshes=new AtomicInteger();var transport=fcm(refreshes);transport.prepare();status.set(401);
        assertThat(transport.send("synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.RETRY);status.set(200);transport.prepare();assertThat(refreshes.get()).isEqualTo(2);
        status.set(404);response.set("{\"error\":{\"details\":[{\"errorCode\":\"UNREGISTERED\"}]}}");assertThat(transport.send("synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.UNREGISTERED);
        status.set(429);assertThat(transport.send("synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.RETRY);
        status.set(200);response.set("{}");assertThat(transport.send("synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.RETRY);
    }
    @Test void wnsUsesEntraClientCredentialsAndGenericToastWithStableTag() {
        var transport=new WnsTransport(PushHttp.client(),json,Clock.systemUTC(),base.resolve("/oauth"),ignored->base.resolve("/push"));transport.prepare();transport.prepare();
        assertThat(transport.send("test-channel",ids).outcome()).isEqualTo(Outcome.ACCEPTED);assertThat(oauthCalls.get()).isEqualTo(1);assertThat(form.get()).contains("grant_type=client_credentials","scope=https%3A%2F%2Fwns.windows.com%2F.default");assertThat(authorization.get()).isEqualTo("Bearer test-wns-access");assertThat(type.get()).isEqualTo("wns/toast");assertThat(tag.get()).hasSize(16);
        String firstTag=tag.get();assertThat(body.get()).contains("&amp;alert_id=","ToastGeneric").doesNotContain("test-secret","heart_rate","spo2","profile_id");transport.send("test-channel",ids);assertThat(tag.get()).isEqualTo(firstTag);
    }
    @Test void wnsClassifiesExpiredChannelsAndRefreshesExpiredAuthentication() {
        var transport=new WnsTransport(PushHttp.client(),json,Clock.systemUTC(),base.resolve("/oauth"),ignored->base.resolve("/push"));transport.prepare();status.set(410);assertThat(transport.send("test-channel",ids).outcome()).isEqualTo(Outcome.UNREGISTERED);
        status.set(401);assertThat(transport.send("test-channel",ids).outcome()).isEqualTo(Outcome.RETRY);status.set(200);transport.prepare();assertThat(oauthCalls.get()).isEqualTo(2);assertThat(transport.send("test-channel",ids).outcome()).isEqualTo(Outcome.ACCEPTED);
    }
    @Test void disabledProvidersNeverPretendDeliveryAndGatewayRejectsExtraData() {
        var fcm=new FcmTransport(false,"",json,Clock.systemUTC());var wns=new WnsTransport(false,"","","",json,Clock.systemUTC());var gateway=new ProviderPushGateway(fcm,wns);gateway.prepare();
        assertThat(gateway.send("ANDROID","synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.UNCONFIGURED);assertThat(gateway.send("WINDOWS","test-channel",ids).outcome()).isEqualTo(Outcome.UNCONFIGURED);assertThat(calls.get()).isZero();
        assertThatThrownBy(()->gateway.send("ANDROID","token",Map.of("notification_id",ids.get("notification_id"),"alert_id",ids.get("alert_id"),"heart_rate","75"))).isInstanceOf(IllegalArgumentException.class);
    }
    @Test void responseBodyLimitsAndWholeRequestDeadlinePreventStallingADelivery() throws Exception {
        var transport=fcm(new AtomicInteger());transport.prepare();response.set("x".repeat(65537));
        assertThat(transport.send("synthetic-registration-token",ids).outcome()).isEqualTo(Outcome.RETRY);
        server.createContext("/slow",exchange->{
            exchange.sendResponseHeaders(200,2);
            try { Thread.sleep(1000);try(var stream=exchange.getResponseBody()) { stream.write("{}".getBytes(StandardCharsets.UTF_8)); } }
            catch(InterruptedException e) { Thread.currentThread().interrupt(); }
        });
        var request=java.net.http.HttpRequest.newBuilder(base.resolve("/slow")).GET().build();
        assertThatThrownBy(()->PushHttp.send(PushHttp.client(),request,Duration.ofMillis(100))).isInstanceOf(java.io.IOException.class).hasMessageContaining("timed out");
    }
}
