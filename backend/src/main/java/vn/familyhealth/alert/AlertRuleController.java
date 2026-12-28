package vn.familyhealth.alert;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/profiles/{profile}/alert-rules")
public class AlertRuleController {
    private final AlertRuleService service;
    public AlertRuleController(AlertRuleService service) { this.service=service; }
    public record Create(@NotNull AlertRuleService.Metric metric,Double minValue,Double maxValue,@NotNull @Min(0) @Max(3600) Integer durationSeconds,@NotNull Boolean enabled) {
        AlertRuleService.Rule rule() { return new AlertRuleService.Rule(metric,minValue,maxValue,durationSeconds,enabled); }
    }
    public record Update(@NotNull AlertRuleService.Metric metric,Double minValue,Double maxValue,@NotNull @Min(0) @Max(3600) Integer durationSeconds,@NotNull Boolean enabled,@NotNull @Min(1) Integer version) {
        AlertRuleService.Rule rule() { return new AlertRuleService.Rule(metric,minValue,maxValue,durationSeconds,enabled); }
    }
    @GetMapping List<Map<String,Object>> list(@AuthenticationPrincipal Actor a,@PathVariable UUID profile) { return service.list(a,profile); }
    @PostMapping @ResponseStatus(HttpStatus.CREATED) Map<String,Object> create(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@Valid @RequestBody Create r) { return service.create(a,profile,r.rule()); }
    @PutMapping("/{id}") Map<String,Object> update(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@PathVariable UUID id,@Valid @RequestBody Update r) { return service.update(a,profile,id,r.version(),r.rule()); }
}
