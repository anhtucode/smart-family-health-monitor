package vn.familyhealth.family;

import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class FamilyService {
    public enum Role { OWNER,MANAGER,MEMBER }
    private final Db db;private final AuditService audit;private final Clock clock;private final long expiryHours;
    public FamilyService(Db db,AuditService audit,Clock clock,@Value("${app.invitations.expiry-hours}") long expiryHours) {
        this.db=db;this.audit=audit;this.clock=clock;this.expiryHours=expiryHours;
    }
    public List<Map<String,Object>> list(Actor actor) {
        return db.rows("SELECT f.family_id,f.name,f.created_by,m.role FROM families f JOIN family_memberships m ON m.family_id=f.family_id WHERE m.user_id=:user AND m.status='ACTIVE' ORDER BY f.created_at,f.family_id",params("user",actor.userId()));
    }
    public Role requireMember(UUID family,UUID user) {
        var row=db.one("SELECT role FROM family_memberships WHERE family_id=:family AND user_id=:user AND status='ACTIVE'",params("family",family,"user",user)).orElseThrow(ApiException::denied);
        return Role.valueOf(row.get("role").toString());
    }
    private Role requireAdmin(UUID family,UUID user) {
        Role role=requireMember(family,user);if(role==Role.MEMBER) throw ApiException.denied();return role;
    }
    private void lock(UUID family) { db.required("SELECT family_id FROM families WHERE family_id=:id FOR UPDATE",params("id",family)); }
    @Transactional
    public Map<String,Object> create(Actor actor,String name) {
        validateName(name);UUID family=UUID.randomUUID();
        db.update("INSERT INTO families(family_id,created_by,name) VALUES (:id,:user,:name)",params("id",family,"user",actor.userId(),"name",name.trim()));
        db.update("INSERT INTO family_memberships(membership_id,family_id,user_id,role,status) VALUES (:id,:family,:user,'OWNER','ACTIVE')",params("id",UUID.randomUUID(),"family",family,"user",actor.userId()));
        audit.record(actor.userId(),"FAMILY_CREATED","FAMILY",family);return get(actor,family);
    }
    public Map<String,Object> get(Actor actor,UUID family) {
        requireMember(family,actor.userId());return db.required("SELECT family_id,name,created_by,created_at FROM families WHERE family_id=:id",params("id",family));
    }
    @Transactional
    public Map<String,Object> rename(Actor actor,UUID family,String name) {
        validateName(name);lock(family);requireAdmin(family,actor.userId());
        db.update("UPDATE families SET name=:name WHERE family_id=:id",params("name",name.trim(),"id",family));
        audit.record(actor.userId(),"FAMILY_UPDATED","FAMILY",family);return get(actor,family);
    }
    public List<Map<String,Object>> members(Actor actor,UUID family) {
        requireMember(family,actor.userId());
        return db.rows("SELECT u.user_id,u.email,u.display_name,m.role FROM family_memberships m JOIN user_accounts u ON u.user_id=m.user_id WHERE m.family_id=:id AND m.status='ACTIVE' ORDER BY u.display_name,u.user_id",params("id",family));
    }
    @Transactional
    public Map<String,Object> invite(Actor actor,UUID family,String email) {
        lock(family);requireAdmin(family,actor.userId());email=AuthService.email(email);
        var args=params("family",family,"email",email,"now",OffsetDateTime.now(clock));
        if(db.exists("SELECT m.membership_id FROM family_memberships m JOIN user_accounts u ON u.user_id=m.user_id WHERE m.family_id=:family AND u.email=:email AND m.status='ACTIVE'",args))
            throw ApiException.conflict("Người nhận đã là thành viên.");
        if(db.exists("SELECT invitation_id FROM family_invitations WHERE family_id=:family AND invited_email=:email AND accepted_at IS NULL AND expires_at>:now",args))
            throw ApiException.conflict("Đã có lời mời còn hiệu lực cho email này.");
        String token=Tokens.generate();UUID id=UUID.randomUUID();var expires=OffsetDateTime.now(clock).plusHours(expiryHours);
        db.update("INSERT INTO family_invitations(invitation_id,family_id,invited_email,invited_by,token_hash,expires_at) VALUES (:id,:family,:email,:by,:hash,:expires)",params("id",id,"family",family,"email",email,"by",actor.userId(),"hash",Tokens.hash(token),"expires",expires));
        audit.record(actor.userId(),"FAMILY_INVITED","FAMILY",family,Map.of("invitation_id",id,"invited_email",email));
        return params("invitation_id",id,"family_id",family,"invited_email",email,"invitation_token",token,"expires_at",expires);
    }
    @Transactional
    public Map<String,Object> accept(Actor actor,String token) {
        if(!Tokens.validFormat(token)) throw ApiException.bad("Lời mời không hợp lệ.");
        var args=params("hash",Tokens.hash(token));
        var located=db.one("SELECT family_id FROM family_invitations WHERE token_hash=:hash",args).orElseThrow(()->ApiException.bad("Lời mời không hợp lệ."));
        UUID family=Db.uuid(located,"family_id");lock(family);
        var invitation=db.required("SELECT * FROM family_invitations WHERE token_hash=:hash FOR UPDATE",args);
        if(!actor.email().equals(invitation.get("invited_email"))) throw ApiException.denied();
        if(!db.exists("SELECT invitation_id FROM family_invitations WHERE token_hash=:hash AND accepted_at IS NULL AND expires_at>:now",params("hash",Tokens.hash(token),"now",OffsetDateTime.now(clock))))
            throw ApiException.conflict("Lời mời đã dùng hoặc đã hết hạn.");
        var memberArgs=params("family",family,"user",actor.userId());
        var existing=db.one("SELECT status FROM family_memberships WHERE family_id=:family AND user_id=:user",memberArgs);
        if(existing.isPresent() && existing.get().get("status").equals("ACTIVE")) throw ApiException.conflict("Đã là thành viên.");
        if(existing.isPresent()) db.update("UPDATE family_memberships SET status='ACTIVE',role='MEMBER' WHERE family_id=:family AND user_id=:user",memberArgs);
        else db.update("INSERT INTO family_memberships(membership_id,family_id,user_id,role,status) VALUES (:id,:family,:user,'MEMBER','ACTIVE')",params("id",UUID.randomUUID(),"family",family,"user",actor.userId()));
        db.update("UPDATE family_invitations SET accepted_at=:now WHERE invitation_id=:id",params("now",OffsetDateTime.now(clock),"id",invitation.get("invitation_id")));
        audit.record(actor.userId(),"FAMILY_JOINED","FAMILY",family);return get(actor,family);
    }
    @Transactional
    public void changeRole(Actor actor,UUID family,UUID member,Role nextRole) {
        lock(family);Role acting=requireAdmin(family,actor.userId());Role previous=requireMember(family,member);
        if(acting!=Role.OWNER && (previous==Role.OWNER || nextRole==Role.OWNER)) throw ApiException.denied();
        if(previous==Role.OWNER && nextRole!=Role.OWNER) protectLastOwner(family);
        db.update("UPDATE family_memberships SET role=:role WHERE family_id=:family AND user_id=:user AND status='ACTIVE'",params("role",nextRole.name(),"family",family,"user",member));
        audit.record(actor.userId(),"FAMILY_ROLE_CHANGED","FAMILY",family,Map.of("member_user_id",member,"previous_role",previous.name(),"next_role",nextRole.name()));
    }
    @Transactional
    public void leave(Actor actor,UUID family) {
        lock(family);if(requireMember(family,actor.userId())==Role.OWNER) protectLastOwner(family);
        db.update("UPDATE family_memberships SET status='LEFT' WHERE family_id=:family AND user_id=:user",params("family",family,"user",actor.userId()));
        // Family membership never implicitly grants or revokes independent profile access.
        audit.record(actor.userId(),"FAMILY_LEFT","FAMILY",family);
    }
    private void protectLastOwner(UUID family) {
        if(db.count("SELECT COUNT(*) FROM family_memberships WHERE family_id=:family AND role='OWNER' AND status='ACTIVE'",params("family",family))<=1)
            throw ApiException.conflict("Cần chuyển quyền Owner trước khi rời gia đình hoặc đổi vai trò.");
    }
    private void validateName(String name) { if(name.isBlank()) throw ApiException.bad("Tên gia đình không được trống."); }
}
