package vn.familyhealth.health;

import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

/** Shared read-only functions for REST and, later, the AI tool boundary. */
@Service
public class HealthQueryService {
    public enum Bucket {
        MINUTE(60),FIVE_MINUTES(300),FIFTEEN_MINUTES(900),HOUR(3600),DAY(86400);
        final int seconds;Bucket(int seconds) { this.seconds=seconds; }
    }
    private final Db db;private final PermissionService permissions;
    public HealthQueryService(Db db,PermissionService permissions) { this.db=db;this.permissions=permissions; }
    private static final String VALID="m.quality='VALID' AND m.contact_detected AND m.heart_rate IS NOT NULL AND m.spo2 IS NOT NULL";
    private static final String AGGREGATES="COUNT(*) AS observed_count,COUNT(*) FILTER(WHERE "+VALID+") AS valid_count,"+
        "COUNT(*) FILTER(WHERE m.quality='INVALID') AS invalid_count,COUNT(*) FILTER(WHERE m.quality='UNCERTAIN') AS uncertain_count,"+
        "COUNT(*) FILTER(WHERE NOT m.contact_detected) AS no_contact_count,"+
        "MIN(m.measured_at) FILTER(WHERE "+VALID+") AS first_valid_at,MAX(m.measured_at) FILTER(WHERE "+VALID+") AS last_valid_at,"+
        "MIN(m.heart_rate) FILTER(WHERE "+VALID+") AS heart_rate_min,MAX(m.heart_rate) FILTER(WHERE "+VALID+") AS heart_rate_max,AVG(m.heart_rate) FILTER(WHERE "+VALID+") AS heart_rate_avg,"+
        "MIN(m.spo2) FILTER(WHERE "+VALID+") AS spo2_min,MAX(m.spo2) FILTER(WHERE "+VALID+") AS spo2_max,AVG(m.spo2) FILTER(WHERE "+VALID+") AS spo2_avg";
    private static final String SOURCE=" FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.profile_id=:profile AND m.measured_at>=:from AND m.measured_at<:to";
    public static void range(OffsetDateTime from,OffsetDateTime to) {
        if(from==null || to==null || !from.isBefore(to) || Duration.between(from,to).compareTo(Duration.ofDays(31))>0) throw ApiException.bad("Khoảng thời gian phải tăng và tối đa 31 ngày.");
    }
    public Map<String,Object> summary(Actor actor,UUID profile,OffsetDateTime from,OffsetDateTime to) {
        permissions.require(actor.userId(),profile,VIEW_HEALTH);range(from,to);
        var row=db.required("SELECT "+AGGREGATES+SOURCE,params("profile",profile,"from",from,"to",to));decorate(row);
        row.put("profile_id",profile);row.put("from",from);row.put("to",to);return row;
    }
    public Map<String,Object> buckets(Actor actor,UUID profile,OffsetDateTime from,OffsetDateTime to,Bucket bucket) {
        permissions.require(actor.userId(),profile,VIEW_HEALTH);range(from,to);
        if(Duration.between(from,to).toSeconds()>(long)bucket.seconds*2000) throw ApiException.bad("Tối đa 2000 khoảng; chọn bucket lớn hơn.");
        var rows=db.rows("SELECT date_bin(:seconds * INTERVAL '1 second',m.measured_at,TIMESTAMPTZ '1970-01-01 00:00:00+00') AS bucket_start,"+AGGREGATES+SOURCE+" GROUP BY bucket_start ORDER BY bucket_start",params("seconds",bucket.seconds,"profile",profile,"from",from,"to",to));
        rows.forEach(this::decorate);
        return Map.of("profile_id",profile,"from",from,"to",to,"bucket",bucket,"timezone","UTC","bucket_seconds",bucket.seconds,"aggregation","SAMPLE_MEAN","completeness","OBSERVED_ONLY","items",rows);
    }
    private void decorate(Map<String,Object> row) {
        long total=((Number)row.get("observed_count")).longValue(),valid=((Number)row.get("valid_count")).longValue();
        row.put("excluded_count",total-valid);row.put("data_state",total==0?"NO_DATA":valid==0?"NO_VALID_DATA":"AVAILABLE");
        row.put("aggregation","SAMPLE_MEAN");row.put("completeness","OBSERVED_ONLY");
    }
}
