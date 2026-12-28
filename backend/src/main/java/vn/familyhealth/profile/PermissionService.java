package vn.familyhealth.profile;

import java.util.UUID;
import org.springframework.stereotype.Service;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class PermissionService {
    public enum Permission { VIEW_HEALTH,RECEIVE_ALERT,MANAGE_ALERT,MANAGE_PROFILE,MANAGE_DEVICE }
    private final Db db;
    public PermissionService(Db db) { this.db=db; }
    public boolean isManager(UUID user,UUID profile) {
        return db.exists("SELECT manager_grant_id FROM profile_manager_grants WHERE profile_id=:profile AND manager_user_id=:user AND status='ACTIVE'",params("user",user,"profile",profile));
    }
    public void requireManager(UUID user,UUID profile) { if(!isManager(user,profile)) throw ApiException.denied(); }
    public boolean allows(UUID user,UUID profile,Permission permission) {
        if(isManager(user,profile)) return true;
        String column=switch(permission) {
            case VIEW_HEALTH -> "can_view_health";
            case RECEIVE_ALERT -> "can_receive_alert";
            case MANAGE_ALERT -> "can_manage_alert";
            case MANAGE_PROFILE -> "can_manage_profile";
            case MANAGE_DEVICE -> "can_manage_device";
        };
        // Only an enum-selected column is interpolated. User input is always bound.
        return db.exists("SELECT grant_id FROM profile_access_grants WHERE profile_id=:profile AND viewer_user_id=:user AND status='ACTIVE' AND "+column+"=TRUE",params("user",user,"profile",profile));
    }
    public void require(UUID user,UUID profile,Permission permission) { if(!allows(user,profile,permission)) throw ApiException.denied(); }
}
