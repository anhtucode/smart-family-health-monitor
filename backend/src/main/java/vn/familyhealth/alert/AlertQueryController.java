package vn.familyhealth.alert;

import java.time.OffsetDateTime;
import java.util.*;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

@RestController @RequestMapping("/api/profiles/{profile}/alerts")
public class AlertQueryController {
    private final Db db;private final PermissionService permissions;private final ObjectMapper json;
    public AlertQueryController(Db db,PermissionService permissions,ObjectMapper json) { this.db=db;this.permissions=permissions;this.json=json; }
    @GetMapping Map<String,Object> list(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@RequestParam(required=false) String state,@RequestParam(defaultValue="50") int limit,@RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,@RequestParam(required=false) UUID beforeId) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        if(limit<1 || limit>200 || (beforeTime==null)!=(beforeId==null) || (state!=null && !Set.of("ACTIVE","CLEARED").contains(state))) throw ApiException.bad("Bộ lọc/cursor cảnh báo không hợp lệ.");
        String cursor=beforeTime==null?"":" AND (triggered_at<:time OR (triggered_at=:time AND alert_id<:before))";
        var rows=db.rows("SELECT * FROM alert_events WHERE profile_id=:profile"+(state==null?"":" AND lifecycle_state=:state")+cursor+" ORDER BY triggered_at DESC,alert_id DESC LIMIT :limit",params("profile",profile,"state",state,"time",beforeTime,"before",beforeId,"limit",limit+1));
        boolean more=rows.size()>limit;var items=rows.stream().limit(limit).map(this::snapshot).toList();var result=new LinkedHashMap<String,Object>();result.put("items",items);result.put("has_more",more);result.put("next_cursor",more?Map.of("beforeTime",items.getLast().get("triggered_at"),"beforeId",items.getLast().get("alert_id")):null);return result;
    }
    @GetMapping("/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@PathVariable UUID id) { permissions.require(a.userId(),profile,VIEW_HEALTH);return snapshot(db.required("SELECT * FROM alert_events WHERE alert_id=:id AND profile_id=:profile",params("id",id,"profile",profile))); }
    private Map<String,Object> snapshot(Map<String,Object> row) {
        if(row.get("rule_snapshot")!=null) try { row.put("rule_snapshot",json.readTree(row.get("rule_snapshot").toString())); } catch(java.io.IOException e) { throw new IllegalStateException(e); }
        return row;
    }
}
