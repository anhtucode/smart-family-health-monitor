package vn.familyhealth.knowledge;

import java.util.*;
import org.springframework.stereotype.Component;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

/** Production vector adapter. No array, in-memory or SQLite fallback. */
@Component
public class KnowledgeVectors {
    private final Db db;
    public KnowledgeVectors(Db db) { this.db=db; }
    public boolean available() {
        return db.exists("SELECT 1 FROM pg_extension WHERE extname='vector'",Map.of()) && db.exists("SELECT 1 FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='document_chunks' AND column_name='embedding' AND udt_name='vector'",Map.of());
    }
    public void requireAvailable() { if(!available()) throw new ApiException(503,"VECTOR_UNAVAILABLE","PostgreSQL/pgvector chưa sẵn sàng; không thay bằng kết quả giả lập."); }
    public static String vector(List<Double> values,int dimensions) {
        if(dimensions<1 || dimensions>4096 || values==null || values.size()!=dimensions) throw ApiException.bad("Embedding không đúng số chiều.");
        double norm=0;var encoded=new StringJoiner(",","[","]");
        for(Double value:values) { if(value==null || !Double.isFinite(value) || Math.abs(value)>1e10) throw ApiException.bad("Embedding không hữu hạn.");norm+=value*value;encoded.add(Double.toString(value)); }
        if(norm==0) throw ApiException.bad("Không nhận vector toàn 0.");return encoded.toString();
    }
    public void insert(UUID document,DocumentParser.Chunk chunk,String model,int dimensions,List<Double> embedding) {
        db.update("INSERT INTO document_chunks(chunk_id,document_id,chunk_index,content,source_page,embedding_model,embedding_dimensions,embedding) VALUES (:id,:document,:index,:content,:page,:model,:dimensions,CAST(:embedding AS vector))",
            params("id",UUID.randomUUID(),"document",document,"index",chunk.index(),"content",chunk.content(),"page",chunk.page(),"model",model,"dimensions",dimensions,"embedding",vector(embedding,dimensions)));
    }
    public List<Map<String,Object>> search(List<Double> embedding,String model,int dimensions,int limit,double minimum) {
        requireAvailable();String encoded=vector(embedding,dimensions);
        // MATERIALIZED excludes incompatible dimensions before invoking the vector operator.
        return db.rows("WITH eligible AS MATERIALIZED (SELECT c.chunk_id,c.document_id,c.chunk_index,c.content,c.source_page,c.embedding,d.title,d.publisher,d.source_url,d.version FROM document_chunks c JOIN knowledge_documents d ON d.document_id=c.document_id WHERE d.approval_state='APPROVED' AND d.index_state='INDEXED' AND d.effective AND c.embedding_model=:model AND c.embedding_dimensions=:dimensions), scored AS (SELECT chunk_id,document_id,chunk_index,content,source_page,title,publisher,source_url,version,1-(embedding <=> CAST(:embedding AS vector)) AS similarity FROM eligible) SELECT * FROM scored WHERE similarity>=:minimum ORDER BY similarity DESC,chunk_id LIMIT :limit",
            params("model",model,"dimensions",dimensions,"embedding",encoded,"minimum",minimum,"limit",limit));
    }
}
