package vn.familyhealth.device;

import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;
import static vn.familyhealth.shared.Db.params;

@RestController @RequestMapping("/api/profiles/{profile}")
public class MeasurementController {
    private final Db db;private final PermissionService permissions;private final MonitoringReadService monitoring;
    public MeasurementController(Db db,PermissionService permissions,MonitoringReadService monitoring) {
        this.db=db;this.permissions=permissions;this.monitoring=monitoring;
    }
    @GetMapping("/measurements/latest")
    Map<String,Object> latest(@AuthenticationPrincipal Actor a,@PathVariable UUID profile) {
        return monitoring.snapshot(a,profile);
    }
    @GetMapping("/measurements")
    Map<String,Object> history(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,
                              @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
                              @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
                              @RequestParam(defaultValue="200") int limit,
                              @RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,
                              @RequestParam(required=false) UUID beforeId) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        if(!from.isBefore(to) || Duration.between(from,to).compareTo(Duration.ofDays(31))>0 || limit<1 || limit>1000 || (beforeTime==null)!=(beforeId==null)) throw ApiException.bad("Khoảng tra cứu tối đa 31 ngày, limit 1–1000; cursor cần đủ thời gian và ID.");
        String cursor=beforeTime==null?"":" AND (m.measured_at<:before OR (m.measured_at=:before AND m.measurement_id<:beforeId))";
        var rows=db.rows("SELECT m.* FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.profile_id=:profile AND m.measured_at>=:from AND m.measured_at<:to"+cursor+" ORDER BY m.measured_at DESC,m.measurement_id DESC LIMIT :limit",params("profile",profile,"from",from,"to",to,"before",beforeTime,"beforeId",beforeId,"limit",limit+1));
        boolean more=rows.size()>limit;var items=rows.stream().limit(limit).map(this::publicMeasurement).toList();
        var result=new LinkedHashMap<String,Object>();result.put("items",items);result.put("has_more",more);
        result.put("next_cursor",more?Map.of("beforeTime",items.getLast().get("measured_at"),"beforeId",items.getLast().get("measurement_id")):null);return result;
    }
    private Map<String,Object> publicMeasurement(Map<String,Object> source) { var row=new LinkedHashMap<>(source);row.remove("payload_hash");return row; }
}
