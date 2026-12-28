package vn.familyhealth.knowledge;

import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class CitationService {
    private static final String QUALIFIED="d.approval_state='APPROVED' AND d.index_state='INDEXED' AND d.effective";
    private final Db db;
    public CitationService(Db db) { this.db=db; }
    public void attach(UUID message,List<UUID> ids) {
        check(ids);
        if(ids.isEmpty()) return;
        for(int i=0;i<ids.size();i++) db.update("INSERT INTO message_sources(source_id,message_id,chunk_id,citation_order) VALUES (:id,:message,:chunk,:index)",params("id",UUID.randomUUID(),"message",message,"chunk",ids.get(i),"index",i));
    }
    @Transactional public List<Map<String,Object>> check(List<UUID> ids) {
        if(ids==null || ids.size()>5 || ids.stream().anyMatch(Objects::isNull) || new HashSet<>(ids).size()!=ids.size()) throw ApiException.bad("Danh sách trích dẫn không hợp lệ.");
        if(ids.isEmpty()) return List.of();
        // Same document locks serialize final publication/revocation with saving the answer.
        var rows=db.rows("SELECT c.chunk_id,c.document_id,c.chunk_index,c.source_page,d.title,d.publisher,d.source_url,d.version FROM document_chunks c JOIN knowledge_documents d ON d.document_id=c.document_id WHERE c.chunk_id IN (:ids) AND "+QUALIFIED+" ORDER BY d.document_id,c.chunk_id FOR UPDATE OF d",params("ids",ids));
        if(rows.size()!=ids.size()) throw new ApiException(409,"SOURCE_UNAVAILABLE","Nguồn trích dẫn đã bị thu hồi, ngừng công bố hoặc không tồn tại.");
        return rows;
    }
    public boolean available(UUID message) {
        return !db.exists("SELECT s.source_id FROM message_sources s JOIN document_chunks c ON c.chunk_id=s.chunk_id JOIN knowledge_documents d ON d.document_id=c.document_id WHERE s.message_id=:message AND NOT ("+QUALIFIED+")",params("message",message));
    }
    public List<Map<String,Object>> list(UUID message) {
        return db.rows("SELECT c.chunk_id,c.document_id,c.chunk_index,c.source_page,d.title,d.publisher,d.source_url,d.version,s.citation_order FROM message_sources s JOIN document_chunks c ON c.chunk_id=s.chunk_id JOIN knowledge_documents d ON d.document_id=c.document_id WHERE s.message_id=:message AND "+QUALIFIED+" ORDER BY s.citation_order NULLS LAST,s.source_id",params("message",message));
    }
}
