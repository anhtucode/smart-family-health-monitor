package vn.familyhealth;

import com.fasterxml.jackson.databind.*;
import com.sun.net.httpserver.HttpServer;
import io.zonky.test.db.postgres.embedded.EmbeddedPostgres;
import java.io.*;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import org.junit.jupiter.api.*;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.context.*;
import vn.familyhealth.shared.Db;
import vn.familyhealth.knowledge.KnowledgeEmbeddingGateway;
import static vn.familyhealth.shared.Db.params;
import static org.assertj.core.api.Assertions.*;
import static org.awaitility.Awaitility.await;

/** Actual Spring -> FastAPI -> Ollama HTTP protocol -> Spring tools -> PostgreSQL.
 * The Ollama fixture supplies a plan, not a real LLM. Vector retrieval is not part of this suite. */
@SpringBootTest(webEnvironment=SpringBootTest.WebEnvironment.RANDOM_PORT)
@ActiveProfiles("test") @TestInstance(TestInstance.Lifecycle.PER_CLASS)
class AiWireIntegrationTest {
    private static final String KEY="private-integration-service-key-32";
    private static final EmbeddedPostgres PG=postgres();
    private static final int AI_PORT=freePort();
    private static final ObjectMapper JSON=new ObjectMapper();
    private static final HttpServer OLLAMA=ollama();
    private static final ExecutorService EXECUTOR=Executors.newVirtualThreadPerTaskExecutor();
    private static volatile UUID overrideProfile;
    private static volatile CountDownLatch modelEntered,modelRelease;
    private static volatile String modelPayload;
    @LocalServerPort int port;
    @Autowired Db db;
    @Autowired KnowledgeEmbeddingGateway embeddings;
    private Process python;
    private final HttpClient http=HttpClient.newBuilder().version(HttpClient.Version.HTTP_1_1).connectTimeout(Duration.ofSeconds(2)).build();
    @DynamicPropertySource static void properties(DynamicPropertyRegistry p) {
        p.add("spring.datasource.url",()->PG.getJdbcUrl("postgres","postgres"));p.add("spring.datasource.username",()->"postgres");p.add("spring.datasource.password",()->"");p.add("spring.datasource.driver-class-name",()->"org.postgresql.Driver");
        p.add("spring.flyway.locations",()->"classpath:db/migration/identity,classpath:db/migration/monitoring,classpath:db/migration/alerts,classpath:db/migration/knowledge,classpath:db/migration/postgresql");
        p.add("app.ai.enabled",()->true);p.add("app.ai.origin",()->"http://127.0.0.1:"+AI_PORT);p.add("app.ai.service-key",()->KEY);
    }
    private static EmbeddedPostgres postgres() { try { return EmbeddedPostgres.builder().setPort(0).start(); } catch(IOException e) { throw new UncheckedIOException(e); } }
    private static int freePort() { try(var socket=new java.net.ServerSocket(0,0,InetAddress.getByName("127.0.0.1"))) { return socket.getLocalPort(); } catch(IOException e) { throw new UncheckedIOException(e); } }
    private static HttpServer ollama() {
        try {
            var server=HttpServer.create(new InetSocketAddress("127.0.0.1",0),0);
            server.createContext("/api/embed",exchange->{
                var payload=JSON.readTree(exchange.getRequestBody());assertThat(exchange.getRequestHeaders().getFirst("Authorization")).isNull();assertThat(exchange.getRequestHeaders().getFirst("X-AI-Service-Key")).isNull();
                assertThat(payload.get("model").asText()).isEqualTo("embedding-protocol-fixture");assertThat(payload.get("dimensions").asInt()).isEqualTo(3);assertThat(payload.get("truncate").asBoolean()).isFalse();
                var vectors=new ArrayList<List<Double>>();for(var text:payload.get("input")) vectors.add(List.of(1.0,0.5,0.0));
                byte[] bytes=JSON.writeValueAsBytes(Map.of("embeddings",vectors));exchange.sendResponseHeaders(200,bytes.length);exchange.getResponseBody().write(bytes);exchange.close();
            });
            server.createContext("/api/chat",exchange->{
                var request=JSON.readTree(exchange.getRequestBody());modelPayload=request.toString();
                assertThat(exchange.getRequestHeaders().getFirst("Authorization")).isNull();
                var question=JSON.readTree(request.get("messages").get(1).get("content").asText());
                String format=request.path("format").path("title").asText();
                var entered=modelEntered;var release=modelRelease;
                if(entered!=null) { entered.countDown();try { if(!release.await(15,TimeUnit.SECONDS)) throw new IOException("Test did not release model"); } catch(InterruptedException e) { Thread.currentThread().interrupt();throw new IOException(e); } }
                Object plan;
                if("Intent".equals(format)) {
                    assertThat(question.size()).isEqualTo(2);assertThat(question.has("question")).isTrue();assertThat(question.has("history")).isTrue();
                    plan=Map.of("mode","READ_PERSONAL_DATA");
                } else if("HealthNarration".equals(format)) {
                    assertThat(question.has("question")).isFalse();
                    var sourceIds=new ArrayList<String>();for(var source:question.get("health_sources")) sourceIds.add(source.get("source_id").asText());
                    plan=Map.of("text","Kết quả chỉ phản ánh các mẫu được ghi nhận.","source_ids",sourceIds);
                } else {
                    UUID profile=overrideProfile!=null?overrideProfile:UUID.fromString(question.get("selected_profile_ids").get(0).asText());
                    plan=Map.of("calls",List.of(Map.of("name","getHealthStatistics","arguments",Map.of("profileId",profile.toString(),"from","2026-12-01T00:00:00Z","to","2026-12-02T00:00:00Z"))));
                }
                byte[] bytes=JSON.writeValueAsBytes(Map.of("done",true,"message",Map.of("content",JSON.writeValueAsString(plan))));exchange.sendResponseHeaders(200,bytes.length);exchange.getResponseBody().write(bytes);exchange.close();
            });return server;
        } catch(IOException e) { throw new UncheckedIOException(e); }
    }
    @BeforeAll void startAi() throws Exception {
        OLLAMA.setExecutor(EXECUTOR);OLLAMA.start();
        Path root=Path.of("..").toAbsolutePath().normalize();
        String interpreter=System.getenv("AI_TEST_PYTHON");if(interpreter==null) interpreter=root.resolve(".tools/ai-venv/Scripts/python.exe").toString();
        var builder=new ProcessBuilder(interpreter,"-m","uvicorn","assistant.app:create_app","--factory","--host","127.0.0.1","--port",Integer.toString(AI_PORT),"--no-access-log","--log-level","warning");
        builder.directory(root.resolve("ai").toFile()).redirectErrorStream(true).redirectOutput(Path.of("target/ai-wire-service.log").toFile());
        builder.environment().put("AI_SERVICE_KEY",KEY);builder.environment().put("BACKEND_ORIGIN","http://127.0.0.1:"+port);builder.environment().put("OLLAMA_ORIGIN","http://127.0.0.1:"+OLLAMA.getAddress().getPort());builder.environment().put("AI_CHAT_MODEL","protocol-test-fixture");
        builder.environment().put("AI_EMBEDDING_MODEL","embedding-protocol-fixture");builder.environment().put("AI_EMBEDDING_MODEL_ID","embedding-test:revision-1");builder.environment().put("AI_EMBEDDING_DIMENSIONS","3");
        python=builder.start();await().atMost(Duration.ofSeconds(20)).pollInterval(Duration.ofMillis(200)).ignoreExceptions().until(()->{
            if(!python.isAlive()) throw new IllegalStateException("FastAPI startup failed; inspect target/ai-wire-service.log");
            return http.send(HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+AI_PORT+"/health")).timeout(Duration.ofSeconds(1)).build(),HttpResponse.BodyHandlers.discarding()).statusCode()==200;
        });
    }
    @AfterEach void resetModel() { overrideProfile=null;if(modelRelease!=null) modelRelease.countDown();modelEntered=null;modelRelease=null; }
    @AfterAll void stop() throws Exception { if(python!=null) { python.destroy();if(!python.waitFor(5,TimeUnit.SECONDS)) python.destroyForcibly(); } OLLAMA.stop(0);EXECUTOR.shutdownNow();PG.close(); }
    record User(UUID id,String email,String token) {}
    private JsonNode request(String method,String path,String token,Object body,int expected) throws Exception {
        var b=HttpRequest.newBuilder(URI.create("http://127.0.0.1:"+port+path)).timeout(Duration.ofSeconds(25));if(token!=null) b.header("Authorization","Bearer "+token);
        if(body!=null) b.header("Content-Type","application/json");b.method(method,body==null?HttpRequest.BodyPublishers.noBody():HttpRequest.BodyPublishers.ofByteArray(JSON.writeValueAsBytes(body)));
        var response=http.send(b.build(),HttpResponse.BodyHandlers.ofByteArray());assertThat(response.statusCode()).isEqualTo(expected);return response.body().length==0?JSON.nullNode():JSON.readTree(response.body());
    }
    private User user() throws Exception {
        String email=UUID.randomUUID()+"@example.test";var body=Map.of("email",email,"password","Long-Password-1234!","displayName","Wire User");var account=request("POST","/api/auth/register",null,body,201);
        var session=request("POST","/api/auth/login",null,Map.of("email",email,"password","Long-Password-1234!"),200);return new User(UUID.fromString(account.get("user_id").asText()),email,session.get("access_token").asText());
    }
    private UUID profile(User u) throws Exception { return UUID.fromString(request("POST","/api/profiles",u.token(),Map.of("fullName","Wire Profile"),201).get("profile_id").asText()); }
    private UUID conversation(User u) throws Exception { return UUID.fromString(request("POST","/api/ai/conversations",u.token(),null,201).get("conversation_id").asText()); }
    @Test void realServicesReturnBackendStatisticsAndPersistOwnedMessages() throws Exception {
        var u=user();var p=profile(u);var c=conversation(u);UUID device=UUID.randomUUID(),assignment=UUID.randomUUID(),session=UUID.randomUUID();
        db.update("INSERT INTO devices(device_id,serial_number,credential_hash) VALUES (:id,:serial,:hash)",params("id",device,"serial",device.toString(),"hash","0".repeat(64)));
        db.update("INSERT INTO device_assignments(assignment_id,device_id,profile_id,assigned_at,ended_at) VALUES (:id,:device,:profile,TIMESTAMPTZ '2026-12-01 00:00:00+00',TIMESTAMPTZ '2026-12-02 00:00:00+00')",params("id",assignment,"device",device,"profile",p));
        db.update("INSERT INTO monitoring_sessions(session_id,assignment_id,state,started_at,ended_at) VALUES (:id,:assignment,'COMPLETED',TIMESTAMPTZ '2026-12-01 00:00:00+00',TIMESTAMPTZ '2026-12-02 00:00:00+00')",params("id",session,"assignment",assignment));
        for(int i=0;i<2;i++) db.update("INSERT INTO health_measurements(measurement_id,session_id,device_id,message_id,sequence_no,measured_at,heart_rate,spo2,quality,contact_detected) VALUES (:id,:session,:device,:message,:sequence,:at,:hr,98,'VALID',TRUE)",params("id",UUID.randomUUID(),"session",session,"device",device,"message",UUID.randomUUID().toString(),"sequence",i,"at",OffsetDateTime.parse("2026-12-01T01:00:00Z").plusMinutes(i),"hr",80+4*i));
        var reply=request("POST","/api/ai/conversations/"+c+"/messages",u.token(),Map.of("question","Nhịp tim trung bình ngày 1/12/2026?","profileIds",List.of(p)),200);
        assertThat(reply.get("content").asText()).contains("82 bpm","98%","2/2");assertThat(modelPayload).doesNotContain(u.token(),KEY,"credential_hash","user_id");
        assertThat(reply.get("content").asText()).contains("Diễn giải:");assertThat(modelPayload).contains("HealthNarration","heart_rate_avg","82");
        var history=request("GET","/api/ai/conversations/"+c+"/messages",u.token(),null,200);assertThat(history.get("items").size()).isEqualTo(2);
    }
    @Test void realFastApiEmbeddingProtocolChecksModelIdentityDimensionsAndBatchCount() {
        var result=embeddings.embed(List.of("Approved contact text","Approved signal quality text"),"embedding-test:revision-1",3);
        assertThat(result).containsExactly(List.of(1.0,0.5,0.0),List.of(1.0,0.5,0.0));
        assertThatThrownBy(()->embeddings.embed(List.of("Text"),"wrong-model",3)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
    }
    @Test void maliciousPlanCannotEscapeSelectedProfileOverTheRealNetwork() throws Exception {
        var u=user();var p=profile(u);var c=conversation(u);overrideProfile=profile(u);
        request("POST","/api/ai/conversations/"+c+"/messages",u.token(),Map.of("question","Question","profileIds",List.of(p)),403);
        assertThat(db.count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=:id AND role='ASSISTANT'",params("id",c))).isZero();
        assertThat(request("GET","/api/ai/conversations/"+c+"/messages",u.token(),null,200).get("items").get(0).get("status").asText()).isEqualTo("FAILED");
    }
    @Test void revokeWhileModelIsPlanningPreventsToolAnswerAndRedactsQuestion() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);var c=conversation(viewer);
        request("PUT","/api/profiles/"+p+"/grants",owner.token(),Map.of("viewerEmail",viewer.email(),"canViewHealth",true,"canReceiveAlert",false,"canManageAlert",false,"canManageProfile",false,"canManageDevice",false),200);
        modelEntered=new CountDownLatch(1);modelRelease=new CountDownLatch(1);
        var future=EXECUTOR.submit(()->request("POST","/api/ai/conversations/"+c+"/messages",viewer.token(),Map.of("question","Private question","profileIds",List.of(p)),403));
        try { assertThat(modelEntered.await(10,TimeUnit.SECONDS)).isTrue();request("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204); }
        finally { modelRelease.countDown(); }
        future.get(15,TimeUnit.SECONDS);
        var history=request("GET","/api/ai/conversations/"+c+"/messages",viewer.token(),null,200);assertThat(history.toString()).contains("REDACTED").doesNotContain("Private question","82 bpm");
    }
}
