package vn.familyhealth.ai;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.sun.net.httpserver.HttpServer;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
import org.junit.jupiter.api.Test;
import vn.familyhealth.shared.ApiException;
import static org.assertj.core.api.Assertions.*;

class AiGatewayTest {
    @Test void originAndKeyMustBeExplicitAndSecure() {
        for(String uri:List.of("http://example.com","https://user:secret@example.com","https://example.com/path","https://example.com?q=1","file:///tmp/ai"))
            assertThatThrownBy(()->new AiGateway(new ObjectMapper(),true,uri,"x".repeat(32))).isInstanceOf(IllegalArgumentException.class);
        assertThatThrownBy(()->new AiGateway(new ObjectMapper(),true,"http://127.0.0.1:8090","")).isInstanceOf(IllegalArgumentException.class);
    }
    @Test void gatewayPassesBearerOnlyInHeadersAndValidatesReturnedProfileScope() throws Exception {
        var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);var received=new AtomicReference<String>();var response=new AtomicReference<String>();UUID profile=UUID.randomUUID();
        response.set("{\"answer\":\"Factual answer\",\"status\":\"COMPLETED\",\"referenced_profile_ids\":[\""+profile+"\"]}");
        server.createContext("/v1/answer",exchange->{
            received.set(new String(exchange.getRequestBody().readAllBytes(),StandardCharsets.UTF_8));
            assertThat(exchange.getRequestHeaders().getFirst("Authorization")).isEqualTo("Bearer opaque-session");assertThat(exchange.getRequestHeaders().getFirst("X-AI-Service-Key")).isEqualTo("x".repeat(32));
            byte[] bytes=response.get().getBytes(StandardCharsets.UTF_8);exchange.sendResponseHeaders(200,bytes.length);exchange.getResponseBody().write(bytes);exchange.close();
        });server.start();
        try {
            var gateway=new AiGateway(new ObjectMapper(),true,"http://127.0.0.1:"+server.getAddress().getPort(),"x".repeat(32));
            assertThat(gateway.answer("Bearer opaque-session","Question",List.of(profile),List.of()).answer()).isEqualTo("Factual answer");
            assertThat(received.get()).doesNotContain("opaque-session","xxxxxxxx").contains("Question");
            response.set("{\"answer\":\"Wrong profile\",\"status\":\"COMPLETED\",\"referenced_profile_ids\":[\""+UUID.randomUUID()+"\"]}");
            assertThatThrownBy(()->gateway.answer("Bearer opaque-session","Question",List.of(profile),List.of())).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).status()).isEqualTo(503);
            response.set("x".repeat(65537));assertThatThrownBy(()->gateway.answer("Bearer opaque-session","Q",List.of(profile),List.of())).isInstanceOf(ApiException.class);
        } finally { server.stop(0); }
    }
}
