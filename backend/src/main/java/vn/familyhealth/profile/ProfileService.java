package vn.familyhealth.profile;

import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.*;
import vn.familyhealth.family.FamilyService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.*;

@Service
public class ProfileService {
    public record Access(String viewerEmail,boolean canViewHealth,boolean canReceiveAlert,boolean canManageAlert,boolean canManageProfile,boolean canManageDevice) {}
    private final Db db;private final PermissionService permissions;private final FamilyService families;private final AuditService audit;
    public ProfileService(Db db,PermissionService permissions,FamilyService families,AuditService audit) { this.db=db;this.permissions=permissions;this.families=families;this.audit=audit; }
    private static final String VISIBLE="(EXISTS (SELECT 1 FROM profile_manager_grants m WHERE m.profile_id=p.profile_id AND m.manager_user_id=:user AND m.status='ACTIVE') OR EXISTS (SELECT 1 FROM profile_access_grants g WHERE g.profile_id=p.profile_id AND g.viewer_user_id=:user AND g.status='ACTIVE'))";
    public List<Map<String,Object>> list(Actor actor) { return db.rows("SELECT p.* FROM health_profiles p WHERE "+VISIBLE+" ORDER BY p.created_at,p.profile_id",params("user",actor.userId())); }
    public Map<String,Object> get(Actor actor,UUID profile) {
        return db.one("SELECT p.* FROM health_profiles p WHERE p.profile_id=:profile AND "+VISIBLE,params("profile",profile,"user",actor.userId())).orElseThrow(ApiException::denied);
    }
    @Transactional
    public Map<String,Object> create(Actor actor,String name,UUID linkedUser) {
        if(name.isBlank()) throw ApiException.bad("Tên hồ sơ không được trống.");
        if(linkedUser!=null && !linkedUser.equals(actor.userId())) throw ApiException.denied();
        UUID profile=UUID.randomUUID();
        db.update("INSERT INTO health_profiles(profile_id,linked_user_id,full_name) VALUES (:id,:linked,:name)",params("id",profile,"linked",linkedUser,"name",name.trim()));
        db.update("INSERT INTO profile_manager_grants(manager_grant_id,profile_id,manager_user_id,status) VALUES (:id,:profile,:user,'ACTIVE')",params("id",UUID.randomUUID(),"profile",profile,"user",actor.userId()));
        audit.record(actor.userId(),"PROFILE_CREATED","PROFILE",profile);return get(actor,profile);
    }
    @Transactional
    public Map<String,Object> update(Actor actor,UUID profile,String name) {
        permissions.require(actor.userId(),profile,MANAGE_PROFILE);
        if(name.isBlank()) throw ApiException.bad("Tên hồ sơ không được trống.");
        db.update("UPDATE health_profiles SET full_name=:name WHERE profile_id=:id",params("name",name.trim(),"id",profile));
        audit.record(actor.userId(),"PROFILE_UPDATED","PROFILE",profile);return get(actor,profile);
    }
    @Transactional
    public void linkFamily(Actor actor,UUID profile,UUID family) {
        permissions.requireManager(actor.userId(),profile);families.requireMember(family,actor.userId());
        db.update("INSERT INTO family_profile_links(link_id,family_id,profile_id) VALUES (:id,:family,:profile)",params("id",UUID.randomUUID(),"family",family,"profile",profile));
        audit.record(actor.userId(),"PROFILE_LINKED_TO_FAMILY","PROFILE",profile);
    }
    public List<Map<String,Object>> inFamily(Actor actor,UUID family) {
        families.requireMember(family,actor.userId());
        return db.rows("SELECT p.* FROM health_profiles p JOIN family_profile_links f ON f.profile_id=p.profile_id WHERE f.family_id=:family AND "+VISIBLE+" ORDER BY p.full_name,p.profile_id",params("user",actor.userId(),"family",family));
    }
    @Transactional
    public Map<String,Object> grant(Actor actor,UUID profile,Access request) {
        // Serialize grant/revocation changes against the profile row.
        permissions.requireManager(actor.userId(),profile);
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        UUID viewer=Db.uuid(db.one("SELECT user_id FROM user_accounts WHERE email=:email",params("email",AuthService.email(request.viewerEmail()))).orElseThrow(ApiException::missing),"user_id");
        if(!(request.canViewHealth() || request.canReceiveAlert() || request.canManageAlert() || request.canManageProfile() || request.canManageDevice())) throw ApiException.bad("Cần chọn ít nhất một quyền.");
        var args=params("id",UUID.randomUUID(),"profile",profile,"viewer",viewer,"view",request.canViewHealth(),"receive",request.canReceiveAlert(),"alert",request.canManageAlert(),"edit",request.canManageProfile(),"device",request.canManageDevice());
        if(db.exists("SELECT grant_id FROM profile_access_grants WHERE profile_id=:profile AND viewer_user_id=:viewer",args))
            db.update("UPDATE profile_access_grants SET can_view_health=:view,can_receive_alert=:receive,can_manage_alert=:alert,can_manage_profile=:edit,can_manage_device=:device,status='ACTIVE',updated_at=CURRENT_TIMESTAMP WHERE profile_id=:profile AND viewer_user_id=:viewer",args);
        else db.update("INSERT INTO profile_access_grants(grant_id,profile_id,viewer_user_id,can_view_health,can_receive_alert,can_manage_alert,can_manage_profile,can_manage_device,status) VALUES (:id,:profile,:viewer,:view,:receive,:alert,:edit,:device,'ACTIVE')",args);
        audit.record(actor.userId(),"PROFILE_ACCESS_GRANTED","PROFILE",profile,Map.of("viewer_user_id",viewer,"can_view_health",request.canViewHealth(),"can_receive_alert",request.canReceiveAlert(),"can_manage_alert",request.canManageAlert(),"can_manage_profile",request.canManageProfile(),"can_manage_device",request.canManageDevice()));
        return db.required("SELECT * FROM profile_access_grants WHERE profile_id=:profile AND viewer_user_id=:viewer",args);
    }
    @Transactional
    public void revoke(Actor actor,UUID profile,UUID viewer) {
        permissions.requireManager(actor.userId(),profile);
        db.required("SELECT profile_id FROM health_profiles WHERE profile_id=:id FOR UPDATE",params("id",profile));
        int count=db.update("UPDATE profile_access_grants SET status='REVOKED',updated_at=CURRENT_TIMESTAMP WHERE profile_id=:profile AND viewer_user_id=:viewer",params("profile",profile,"viewer",viewer));
        if(count==0) throw ApiException.missing();audit.record(actor.userId(),"PROFILE_ACCESS_REVOKED","PROFILE",profile,Map.of("viewer_user_id",viewer));
    }
    public List<Map<String,Object>> grants(Actor actor,UUID profile) {
        permissions.requireManager(actor.userId(),profile);
        return db.rows("SELECT g.*,u.email,u.display_name FROM profile_access_grants g JOIN user_accounts u ON u.user_id=g.viewer_user_id WHERE g.profile_id=:profile ORDER BY g.updated_at,g.grant_id",params("profile",profile));
    }
    public Map<String,Object> check(Actor actor,UUID profile) {
        get(actor,profile);var result=new LinkedHashMap<String,Object>();
        for(var p:PermissionService.Permission.values()) result.put(p.name(),permissions.allows(actor.userId(),profile,p));
        result.put("is_manager",permissions.isManager(actor.userId(),profile));return result;
    }
}
