package vn.familyhealth.knowledge;

import java.io.*;
import java.net.URI;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class KnowledgeService {
    public record IndexJob(UUID documentId,UUID attempt,UUID userId,UUID sessionId,String storage,String hash,long bytes,String media,Instant startedAt) {}
    public record File(byte[] bytes,String media) {}
    private static final String PUBLIC="document_id,title,source_url,publisher,version,approval_state,index_state,effective,media_type,content_sha256,byte_size,created_at,approved_at,last_error_code";
    private final Db db;private final AuthService auth;private final AuditService audit;private final KnowledgeStorage storage;private final KnowledgeVectors vectors;private final Clock clock;
    private final String model;private final int dimensions;private final double minimum;
    public KnowledgeService(Db db,AuthService auth,AuditService audit,KnowledgeStorage storage,KnowledgeVectors vectors,Clock clock,
        @Value("${app.knowledge.embedding-model-id:}") String model,@Value("${app.knowledge.embedding-dimensions:0}") int dimensions,@Value("${app.knowledge.min-similarity:0.55}") double minimum) {
        this.db=db;this.auth=auth;this.audit=audit;this.storage=storage;this.vectors=vectors;this.clock=clock;this.model=model;this.dimensions=dimensions;this.minimum=minimum;
        if(!Double.isFinite(minimum) || minimum<0 || minimum>1) throw new IllegalArgumentException("RAG similarity must be between 0 and 1");
    }
    private Actor admin(Actor a) { var current=auth.currentSession(a.userId(),a.sessionId()).orElseThrow(ApiException::unauthorized);if(!current.knowledgeAdmin()) throw ApiException.denied();return current; }
    private Map<String,Object> locked(UUID id) { return db.required("SELECT * FROM knowledge_documents WHERE document_id=:id FOR UPDATE",params("id",id)); }
    @Transactional public Map<String,Object> list(Actor a,int limit,OffsetDateTime beforeTime,UUID beforeId) {
        admin(a);if(limit<1 || limit>100 || (beforeTime==null)!=(beforeId==null)) throw ApiException.bad("limit 1–100, cursor cần thời gian và ID.");
        String cursor=beforeId==null?"":" WHERE (created_at<:time OR (created_at=:time AND document_id<:before))";
        var rows=db.rows("SELECT "+PUBLIC+" FROM knowledge_documents"+cursor+" ORDER BY created_at DESC,document_id DESC LIMIT :limit",params("time",beforeTime,"before",beforeId,"limit",limit+1));
        boolean more=rows.size()>limit;var items=rows.stream().limit(limit).toList();return params("items",items,"has_more",more,"next_cursor",more?Map.of("beforeTime",items.getLast().get("created_at"),"beforeId",items.getLast().get("document_id")):null);
    }
    @Transactional public Map<String,Object> get(Actor a,UUID id) { admin(a);return publicDocument(id); }
    private Map<String,Object> publicDocument(UUID id) { return db.required("SELECT "+PUBLIC+" FROM knowledge_documents WHERE document_id=:id",params("id",id)); }
    private static String bounded(String value,int max,String label) { if(value==null || value.isBlank() || value.length()>max) throw ApiException.bad(label+" không được trống hoặc quá dài.");return value.strip(); }
    @Transactional(rollbackFor=IOException.class)
    public Map<String,Object> upload(Actor a,String title,String publisher,String version,String sourceUrl,String media,byte[] bytes) throws IOException {
        admin(a);title=bounded(title,300,"Tên tài liệu");publisher=bounded(publisher,300,"Nhà xuất bản");version=bounded(version,80,"Phiên bản");
        if(sourceUrl!=null && !sourceUrl.isBlank()) {
            try { var url=URI.create(sourceUrl);if(sourceUrl.length()>2000 || !"https".equals(url.getScheme()) || url.getHost()==null || url.getUserInfo()!=null || sourceUrl.codePoints().anyMatch(Character::isISOControl)) throw new IllegalArgumentException(); }
            catch(IllegalArgumentException e) { throw ApiException.bad("URL nguồn phải là HTTPS hợp lệ, không có thông tin đăng nhập."); }
        } else sourceUrl=null;
        if(bytes==null || bytes.length==0 || bytes.length>KnowledgeStorage.MAX_BYTES || !Set.of("application/pdf","text/plain").contains(Objects.toString(media,""))) throw ApiException.bad("Chỉ nhận PDF hoặc TXT UTF-8, tối đa 10 MiB.");
        boolean pdf=bytes.length>=5 && new String(bytes,0,5,java.nio.charset.StandardCharsets.US_ASCII).equals("%PDF-");
        if(pdf!=media.equals("application/pdf")) throw ApiException.bad("Nội dung không khớp loại tệp.");
        UUID id=UUID.randomUUID();String key=storage.store(bytes);
        db.update("INSERT INTO knowledge_documents(document_id,uploaded_by,title,publisher,version,source_url,storage_ref,media_type,content_sha256,byte_size,created_at) VALUES (:id,:user,:title,:publisher,:version,:url,:key,:media,:hash,:bytes,:now)",params("id",id,"user",a.userId(),"title",title,"publisher",publisher,"version",version,"url",sourceUrl,"key",key,"media",media,"hash",KnowledgeStorage.sha(bytes),"bytes",bytes.length,"now",Times.now(clock)));
        audit.record(a.userId(),"KNOWLEDGE_UPLOADED","KNOWLEDGE_DOCUMENT",id,Map.of("sha256",KnowledgeStorage.sha(bytes),"bytes",bytes.length));return publicDocument(id);
    }
    @Transactional public Map<String,Object> review(Actor a,UUID id,String decision) {
        admin(a);var row=locked(id);
        if(!Set.of("APPROVED","REJECTED","REVOKED").contains(Objects.toString(decision,""))) throw ApiException.bad("Quyết định phải là APPROVED, REJECTED hoặc REVOKED.");
        String state=row.get("approval_state").toString();if(!(state.equals("PENDING") && !decision.equals("REVOKED") || state.equals("APPROVED") && decision.equals("REVOKED"))) throw ApiException.conflict("Không thể chuyển trạng thái phê duyệt này. Nội dung/phiên bản là bất biến; hãy tải bản mới.");
        db.update("UPDATE knowledge_documents SET approval_state=:state,approved_by=CASE WHEN :state='APPROVED' THEN :user ELSE approved_by END,approved_at=CASE WHEN :state='APPROVED' THEN :now ELSE approved_at END,effective=FALSE,index_state=CASE WHEN :state='REVOKED' AND index_state='INDEXING' THEN 'FAILED' ELSE index_state END,last_error_code=CASE WHEN :state='REVOKED' THEN 'DOCUMENT_REVOKED' ELSE NULL END WHERE document_id=:id",params("id",id,"state",decision,"user",a.userId(),"now",Times.now(clock)));
        audit.record(a.userId(),"KNOWLEDGE_"+decision,"KNOWLEDGE_DOCUMENT",id);return publicDocument(id);
    }
    @Transactional public Map<String,Object> publish(Actor a,UUID id,boolean effective) {
        admin(a);var row=locked(id);
        if(effective && !(row.get("approval_state").equals("APPROVED") && row.get("index_state").equals("INDEXED") && row.get("approved_by")!=null && db.exists("SELECT chunk_id FROM document_chunks WHERE document_id=:id",params("id",id)))) throw ApiException.conflict("Chỉ công bố tài liệu đã duyệt và lập chỉ mục đầy đủ.");
        db.update("UPDATE knowledge_documents SET effective=:effective WHERE document_id=:id",params("id",id,"effective",effective));audit.record(a.userId(),effective?"KNOWLEDGE_PUBLISHED":"KNOWLEDGE_UNPUBLISHED","KNOWLEDGE_DOCUMENT",id);return publicDocument(id);
    }
    public void requireEmbedding() { if(model.isBlank() || model.length()>200 || dimensions<1 || dimensions>4096) throw new ApiException(503,"EMBEDDING_UNAVAILABLE","Chưa cấu hình embedding model ID và số chiều nhất quán."); }
    @Transactional public Map<String,Object> requestIndex(Actor a,UUID id) {
        admin(a);var row=locked(id);
        if(!row.get("approval_state").equals("APPROVED")) throw ApiException.conflict("Chỉ lập chỉ mục tài liệu đã duyệt.");
        if(Set.of("INDEXING","INDEXED").contains(row.get("index_state").toString())) throw ApiException.conflict("Đang lập chỉ mục hoặc phiên bản đã có chỉ mục bất biến.");
        vectors.requireAvailable();requireEmbedding();UUID attempt=UUID.randomUUID();
        db.update("UPDATE knowledge_documents SET index_state='INDEXING',effective=FALSE,index_attempt_id=:attempt,index_requested_at=:now,index_started_at=NULL,index_requested_by=:user,index_request_session_id=:session,last_error_code=NULL WHERE document_id=:id",params("id",id,"attempt",attempt,"now",Times.now(clock),"user",a.userId(),"session",a.sessionId()));
        audit.record(a.userId(),"KNOWLEDGE_INDEX_REQUESTED","KNOWLEDGE_DOCUMENT",id);return Map.of("document_id",id,"attempt_id",attempt,"index_state","INDEXING");
    }
    @Transactional public Optional<IndexJob> claimIndex() {
        db.update("UPDATE knowledge_documents SET index_state='FAILED',effective=FALSE,last_error_code='INDEX_TIMEOUT' WHERE index_state='INDEXING' AND index_requested_at<:cutoff",params("cutoff",Times.now(clock).minusMinutes(15)));
        var next=db.one("SELECT * FROM knowledge_documents WHERE index_state='INDEXING' AND approval_state='APPROVED' AND index_started_at IS NULL ORDER BY index_requested_at,document_id LIMIT 1 FOR UPDATE SKIP LOCKED",Map.of());
        if(next.isEmpty()) return Optional.empty();var row=next.get();Instant now=clock.instant();
        db.update("UPDATE knowledge_documents SET index_started_at=:now WHERE document_id=:id",params("now",Times.now(clock),"id",row.get("document_id")));
        return Optional.of(new IndexJob(Db.uuid(row,"document_id"),Db.uuid(row,"index_attempt_id"),Db.uuid(row,"index_requested_by"),Db.uuid(row,"index_request_session_id"),Objects.toString(row.get("storage_ref")),Objects.toString(row.get("content_sha256")),((Number)row.get("byte_size")).longValue(),Objects.toString(row.get("media_type")),now));
    }
    public Actor checkJob(IndexJob job) {
        Actor actor=auth.currentSession(job.userId(),job.sessionId()).orElseThrow(ApiException::unauthorized);if(!actor.knowledgeAdmin()) throw ApiException.denied();
        if(Duration.between(job.startedAt(),clock.instant()).compareTo(Duration.ofMinutes(12))>0 || !db.exists("SELECT document_id FROM knowledge_documents WHERE document_id=:id AND index_attempt_id=:attempt AND index_state='INDEXING' AND approval_state='APPROVED'",params("id",job.documentId(),"attempt",job.attempt()))) throw ApiException.conflict("Lượt lập chỉ mục không còn hiệu lực.");return actor;
    }
    @Transactional public void completeIndex(IndexJob job,List<DocumentParser.Chunk> chunks,List<List<Double>> embeddings) {
        locked(job.documentId());Actor actor=checkJob(job);requireEmbedding();
        if(chunks.isEmpty() || chunks.size()!=embeddings.size() || chunks.size()>300) throw new IllegalArgumentException("Incomplete document index");
        for(int i=0;i<chunks.size();i++) vectors.insert(job.documentId(),chunks.get(i),model,dimensions,embeddings.get(i));
        db.update("UPDATE knowledge_documents SET index_state='INDEXED',effective=FALSE,last_error_code=NULL WHERE document_id=:id",params("id",job.documentId()));
        audit.record(actor.userId(),"KNOWLEDGE_INDEXED","KNOWLEDGE_DOCUMENT",job.documentId(),Map.of("chunks",chunks.size(),"model",model,"dimensions",dimensions));
    }
    @Transactional public void failIndex(IndexJob job,String code) {
        if(db.update("UPDATE knowledge_documents SET index_state='FAILED',effective=FALSE,last_error_code=:code WHERE document_id=:id AND index_attempt_id=:attempt AND index_state='INDEXING'",params("id",job.documentId(),"attempt",job.attempt(),"code",code))>0) audit.record(job.userId(),"KNOWLEDGE_INDEX_FAILED","KNOWLEDGE_DOCUMENT",job.documentId(),Map.of("code",code));
    }
    @Transactional public File file(Actor a,UUID id) throws IOException {
        var row=readable(a,id);
        return new File(storage.read(row.get("storage_ref").toString(),Objects.toString(row.get("content_sha256")),((Number)row.get("byte_size")).longValue()),row.get("media_type").toString());
    }
    private Map<String,Object> readable(Actor a,UUID id) {
        var row=locked(id);boolean isAdmin=auth.currentSession(a.userId(),a.sessionId()).map(Actor::knowledgeAdmin).orElseThrow(ApiException::unauthorized);
        if(!isAdmin && !(row.get("approval_state").equals("APPROVED") && row.get("index_state").equals("INDEXED") && Boolean.TRUE.equals(row.get("effective")))) throw ApiException.denied();
        return row;
    }
    @Transactional public void requireReadable(Actor a,UUID id) { readable(a,id); }
    public Map<String,Object> search(Actor a,String suppliedModel,int suppliedDimensions,List<Double> embedding,int limit) {
        if(auth.currentSession(a.userId(),a.sessionId()).isEmpty()) throw ApiException.unauthorized();requireEmbedding();
        if(!model.equals(suppliedModel) || dimensions!=suppliedDimensions || limit<1 || limit>5) throw ApiException.bad("Model/số chiều/top-k không khớp cấu hình.");
        return Map.of("items",vectors.search(embedding,model,dimensions,limit,minimum),"model_id",model,"dimensions",dimensions,"min_similarity",minimum);
    }
    public String embeddingModel() { return model; } public int embeddingDimensions() { return dimensions; }
}
