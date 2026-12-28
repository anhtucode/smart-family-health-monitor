package vn.familyhealth.knowledge;

import java.net.URI;
import java.net.http.*;
import java.time.Duration;
import java.util.*;
import com.fasterxml.jackson.databind.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import vn.familyhealth.ai.AiGateway;
import vn.familyhealth.shared.*;

@Component
public class KnowledgeEmbeddingGateway {
    private final AiGateway ai;private final URI endpoint;private final String key;private final ObjectMapper json;private final HttpClient http=LimitedHttp.client();
    public KnowledgeEmbeddingGateway(AiGateway ai,ObjectMapper json,@Value("${app.ai.origin:http://127.0.0.1:8090}") String origin,@Value("${app.ai.service-key:}") String key) {
        this.ai=ai;this.json=json;this.key=key;endpoint=URI.create(origin).resolve("/v1/embed");
    }
    public List<List<Double>> embed(List<String> texts,String model,int dimensions) {
        ai.requireEnabled();if(texts.isEmpty() || texts.size()>16) throw new IllegalArgumentException("Embedding batch 1–16");
        try {
            byte[] body=json.writeValueAsBytes(Map.of("texts",texts,"model_id",model,"dimensions",dimensions));
            var request=HttpRequest.newBuilder(endpoint).header("Content-Type","application/json").header("X-AI-Service-Key",key).timeout(Duration.ofSeconds(65)).POST(HttpRequest.BodyPublishers.ofByteArray(body)).build();
            var response=LimitedHttp.send(http,request,Duration.ofSeconds(65),2*1024*1024);
            if(response.statusCode()!=200) throw unavailable();var result=json.readTree(response.body());
            if(!model.equals(result.path("model_id").asText()) || dimensions!=result.path("dimensions").asInt() || !result.path("vectors").isArray() || result.path("vectors").size()!=texts.size()) throw unavailable();
            var vectors=new ArrayList<List<Double>>();for(var row:result.get("vectors")) {
                if(!row.isArray()) throw unavailable();var values=new ArrayList<Double>();for(var number:row) { if(!number.isNumber()) throw unavailable();values.add(number.asDouble()); }
                KnowledgeVectors.vector(values,dimensions);vectors.add(values);
            }return vectors;
        } catch(InterruptedException e) { Thread.currentThread().interrupt();throw unavailable(); }
        catch(Exception e) { throw unavailable(); }
    }
    private static ApiException unavailable() { return new ApiException(503,"EMBEDDING_UNAVAILABLE","Dịch vụ embedding chưa sẵn sàng hoặc trả sai model/số chiều."); }
}
