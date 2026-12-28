package vn.familyhealth.ai;

import java.time.*;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import vn.familyhealth.knowledge.CitationService;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

@Service
public class ConversationService {
    public record Turn(UUID messageId,List<UUID> profiles,List<Map<String,Object>> history) {}
    private final Db db;private final PermissionService permissions;private final AuthService auth;private final ObjectMapper json;private final Clock clock;private final CitationService citations;
    public ConversationService(Db db,PermissionService permissions,AuthService auth,ObjectMapper json,Clock clock,CitationService citations) { this.db=db;this.permissions=permissions;this.auth=auth;this.json=json;this.clock=clock;this.citations=citations; }
    public Map<String,Object> list(Actor a,int limit,OffsetDateTime beforeTime,UUID beforeId) {
        if(limit<1 || limit>100 || (beforeTime==null)!=(beforeId==null)) throw ApiException.bad("limit 1–100; cursor cần thời gian và ID.");
        // Titles are neutral user labels; generated titles must never contain health information.
        String cursor=beforeTime==null?"":" AND (created_at<:time OR (created_at=:time AND conversation_id<:before))";
        var rows=db.rows("SELECT conversation_id,title,archived,created_at FROM ai_conversations WHERE user_id=:user"+cursor+" ORDER BY created_at DESC,conversation_id DESC LIMIT :limit",params("user",a.userId(),"time",beforeTime,"before",beforeId,"limit",limit+1));
        boolean more=rows.size()>limit;var items=rows.stream().limit(limit).toList();return params("items",items,"has_more",more,"next_cursor",more?Map.of("beforeTime",items.getLast().get("created_at"),"beforeId",items.getLast().get("conversation_id")):null);
    }
    @Transactional public Map<String,Object> create(Actor a) {
        UUID id=UUID.randomUUID();db.update("INSERT INTO ai_conversations(conversation_id,user_id,title,created_at) VALUES (:id,:user,'Hội thoại',:now)",params("id",id,"user",a.userId(),"now",Times.now(clock)));
        return owned(a,id);
    }
    private Map<String,Object> owned(Actor a,UUID id) { return db.required("SELECT * FROM ai_conversations WHERE conversation_id=:id AND user_id=:user FOR UPDATE",params("id",id,"user",a.userId())); }
    @Transactional public void archive(Actor a,UUID id,boolean archived) { owned(a,id);db.update("UPDATE ai_conversations SET archived=:value WHERE conversation_id=:id",params("id",id,"value",archived)); }
    @Transactional public void delete(Actor a,UUID id) {
        owned(a,id);db.update("DELETE FROM message_sources WHERE message_id IN (SELECT message_id FROM ai_messages WHERE conversation_id=:id)",params("id",id));
        db.update("DELETE FROM ai_messages WHERE conversation_id=:id",params("id",id));db.update("DELETE FROM ai_conversations WHERE conversation_id=:id",params("id",id));
    }
    @Transactional public Map<String,Object> messages(Actor a,UUID id,OffsetDateTime beforeTime,UUID beforeId,int limit) {
        owned(a,id);if(limit<1 || limit>100 || (beforeTime==null)!=(beforeId==null)) throw ApiException.bad("Cursor cần thời gian và ID; limit 1–100.");
        String cursor=beforeId==null?"":" AND (created_at<:time OR (created_at=:time AND message_id<:before))";
        var rows=db.rows("SELECT * FROM ai_messages WHERE conversation_id=:id"+cursor+" ORDER BY created_at DESC,message_id DESC LIMIT :limit",params("id",id,"time",beforeTime,"before",beforeId,"limit",limit+1));
        var items=new ArrayList<Map<String,Object>>();for(var row:rows.stream().limit(limit).toList()) items.add(visible(a,row));
        boolean more=rows.size()>limit;var next=more?Map.of("beforeTime",items.getLast().get("created_at"),"beforeId",items.getLast().get("message_id")):null;
        Collections.reverse(items);return params("items",items,"has_more",more,"next_cursor",next);
    }
    private List<UUID> references(Map<String,Object> row) {
        try { var node=json.readTree(row.get("referenced_profile_ids").toString());var ids=new ArrayList<UUID>();for(var item:node) ids.add(UUID.fromString(item.asText()));return ids; }
        catch(Exception e) { throw new IllegalStateException("Invalid stored profile references",e); }
    }
    private Map<String,Object> visible(Actor a,Map<String,Object> row) {
        var result=new LinkedHashMap<>(row);result.remove("referenced_profile_ids");result.remove("conversation_id");
        if(references(row).stream().anyMatch(p->!permissions.allows(a.userId(),p,VIEW_HEALTH))) {
            result.put("content","Nội dung đã ẩn vì bạn không còn quyền xem hồ sơ liên quan.");result.put("status","REDACTED");
            result.put("citations",List.of());
        } else if(!citations.available(Db.uuid(row,"message_id"))) {
            result.put("content","Nội dung đã ẩn vì nguồn kiến thức liên quan không còn hiệu lực.");result.put("status","SOURCE_WITHDRAWN");result.put("citations",List.of());
        } else {
            result.put("citations",citations.list(Db.uuid(row,"message_id")));
        }
        return result;
    }
    private void checkProfiles(Actor a,List<UUID> profiles) {
        for(UUID p:profiles.stream().sorted().toList()) {
            db.one("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",p)).orElseThrow(ApiException::denied);
            permissions.require(a.userId(),p,VIEW_HEALTH);
        }
        if(!db.exists("SELECT session_id FROM auth_sessions WHERE session_id=:id AND user_id=:user AND revoked_at IS NULL AND expires_at>:now FOR SHARE",params("id",a.sessionId(),"user",a.userId(),"now",Times.now(clock))) || auth.currentSession(a.userId(),a.sessionId()).isEmpty()) throw ApiException.unauthorized();
    }
    @Transactional public Turn begin(Actor a,UUID id,String question,List<UUID> selected) {
        var conversation=owned(a,id);if(Boolean.TRUE.equals(conversation.get("archived"))) throw ApiException.conflict("Hãy mở lại hội thoại trước khi gửi câu hỏi.");
        if(question==null || question.isBlank() || question.length()>4000 || selected==null || selected.size()>4 || selected.stream().anyMatch(Objects::isNull)) throw ApiException.bad("Câu hỏi 1–4000 ký tự, tối đa 4 hồ sơ được chọn rõ ràng.");
        var profiles=selected.stream().distinct().sorted().toList();checkProfiles(a,profiles);
        db.update("UPDATE ai_messages SET status='FAILED' WHERE conversation_id=:id AND status='PENDING' AND created_at<:cutoff",params("id",id,"cutoff",Times.now(clock).minusMinutes(3)));
        if(db.exists("SELECT message_id FROM ai_messages WHERE conversation_id=:id AND status='PENDING'",params("id",id))) throw ApiException.conflict("Hội thoại đang xử lý một câu hỏi.");
        var history=new ArrayList<Map<String,Object>>();int length=0;
        for(var row:db.rows("SELECT * FROM ai_messages WHERE conversation_id=:id AND status IN ('COMPLETED','NEEDS_CLARIFICATION','KNOWLEDGE_UNAVAILABLE') AND role IN ('USER','ASSISTANT') ORDER BY created_at DESC,message_id DESC LIMIT 12",params("id",id))) {
            var refs=references(row);String content=row.get("content").toString();
            if(!profiles.containsAll(refs) || refs.stream().anyMatch(p->!permissions.allows(a.userId(),p,VIEW_HEALTH)) || !citations.available(Db.uuid(row,"message_id")) || length+content.length()>12000) continue;
            history.add(Map.of("role",row.get("role").toString().toLowerCase(Locale.ROOT),"content",content));length+=content.length();
        }
        Collections.reverse(history);UUID message=UUID.randomUUID();
        db.update("INSERT INTO ai_messages(message_id,conversation_id,role,content,referenced_profile_ids,status,created_at) VALUES (:message,:id,'USER',:text,CAST(:refs AS jsonb),'PENDING',:now)",params("message",message,"id",id,"text",question.trim(),"refs",encode(profiles),"now",Times.now(clock)));
        return new Turn(message,profiles,history);
    }
    @Transactional public Map<String,Object> complete(Actor a,UUID id,Turn turn,AiGateway.Reply reply) {
        owned(a,id);checkProfiles(a,turn.profiles());
        if(!db.exists("SELECT message_id FROM ai_messages WHERE message_id=:message AND conversation_id=:id AND status='PENDING'",params("message",turn.messageId(),"id",id))) throw ApiException.conflict("Yêu cầu không còn hiệu lực.");
        var refs=new TreeSet<UUID>(turn.profiles());refs.addAll(reply.referenced_profile_ids());
        if(!turn.profiles().containsAll(refs)) throw ApiException.denied();
        UUID message=UUID.randomUUID();db.update("UPDATE ai_messages SET status='COMPLETED' WHERE message_id=:id",params("id",turn.messageId()));
        db.update("INSERT INTO ai_messages(message_id,conversation_id,role,content,referenced_profile_ids,status,created_at) VALUES (:message,:id,'ASSISTANT',:text,CAST(:refs AS jsonb),:status,:now)",params("message",message,"id",id,"text",reply.answer(),"refs",encode(refs),"status",reply.status(),"now",Times.now(clock).plusNanos(1000)));
        citations.attach(message,reply.source_chunk_ids());
        return Map.of("message_id",message,"role","ASSISTANT","content",reply.answer(),"status",reply.status(),"citations",citations.list(message));
    }
    @Transactional public void fail(Actor a,UUID id,UUID message) { db.update("UPDATE ai_messages SET status='FAILED' WHERE message_id=:message AND conversation_id=:id AND status='PENDING' AND EXISTS(SELECT 1 FROM ai_conversations c WHERE c.conversation_id=:id AND c.user_id=:user)",params("message",message,"id",id,"user",a.userId())); }
    private String encode(Collection<UUID> ids) { try { return json.writeValueAsString(ids); } catch(Exception e) { throw new IllegalStateException(e); } }
}
