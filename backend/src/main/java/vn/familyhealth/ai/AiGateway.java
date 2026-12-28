package vn.familyhealth.ai;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import vn.familyhealth.shared.*;

@Service
public class AiGateway {
    public record Reply(String answer,String status,List<UUID> referenced_profile_ids,List<UUID> source_chunk_ids) {
        public Reply { source_chunk_ids=source_chunk_ids==null?List.of():List.copyOf(source_chunk_ids); }
        public Reply(String answer,String status,List<UUID> profiles) { this(answer,status,profiles,List.of()); }
    }
    private final boolean enabled;private final URI endpoint;private final String key;private final ObjectMapper json;private final HttpClient http=LimitedHttp.client();
    public AiGateway(ObjectMapper json,@Value("${app.ai.enabled:false}") boolean enabled,@Value("${app.ai.origin:http://127.0.0.1:8090}") String origin,@Value("${app.ai.service-key:}") String key) {
        this.json=json;this.enabled=enabled;this.key=key;
        URI uri=URI.create(origin);boolean local=Set.of("localhost","127.0.0.1","[::1]").contains(Objects.toString(uri.getHost(),""));
        if(uri.getHost()==null || uri.getUserInfo()!=null || uri.getRawQuery()!=null || uri.getFragment()!=null || !(uri.getPath().isEmpty() || uri.getPath().equals("/")) || !(uri.getScheme().equals("https") || uri.getScheme().equals("http") && local)) throw new IllegalArgumentException("AI origin must be HTTPS or loopback HTTP, without path or credentials");
        if(enabled && key.length()<32) throw new IllegalArgumentException("AI service key must contain at least 32 characters");
        endpoint=uri.resolve("/v1/answer");
    }
    public void requireEnabled() { if(!enabled) throw unavailable(); }
    public Reply answer(String bearer,String question,List<UUID> profiles,List<Map<String,Object>> history) {
        requireEnabled();
        try {
            var body=json.writeValueAsBytes(Map.of("question",question,"profile_ids",profiles,"history",history));
            var request=HttpRequest.newBuilder(endpoint).timeout(Duration.ofSeconds(110)).header("Content-Type","application/json").header("Authorization",bearer).header("X-AI-Service-Key",key).POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
            var response=LimitedHttp.send(http,request,Duration.ofSeconds(110),65536);
            if(response.statusCode()==401) throw ApiException.unauthorized();
            if(response.statusCode()==403) throw ApiException.denied();
            if(response.statusCode()!=200) throw unavailable();
            Reply reply=json.readValue(response.body(),Reply.class);
            if(reply.answer()==null || reply.answer().isBlank() || reply.answer().length()>24000 || !Set.of("COMPLETED","NEEDS_CLARIFICATION","KNOWLEDGE_UNAVAILABLE").contains(Objects.toString(reply.status(),"")) || reply.referenced_profile_ids()==null || !profiles.containsAll(reply.referenced_profile_ids())) throw unavailable();
            if(reply.source_chunk_ids().size()>5 || new HashSet<>(reply.source_chunk_ids()).size()!=reply.source_chunk_ids().size()) throw unavailable();
            return reply;
        } catch(ApiException e) { throw e; }
        catch(InterruptedException e) { Thread.currentThread().interrupt();throw unavailable(); }
        catch(Exception e) { throw unavailable(); }
    }
    private static ApiException unavailable() { return new ApiException(503,"AI_UNAVAILABLE","Dịch vụ AI chưa sẵn sàng. Không có câu trả lời hoặc số đo được tạo thay thế."); }
}
