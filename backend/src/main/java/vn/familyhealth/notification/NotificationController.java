package vn.familyhealth.notification;

import java.time.OffsetDateTime;
import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api")
public class NotificationController {
    private final NotificationService service;
    public NotificationController(NotificationService service) { this.service=service; }
    public record Endpoint(@NotNull @Pattern(regexp="ANDROID|WINDOWS") String platform,@NotBlank @Size(min=20,max=4096) String token) {}
    @GetMapping("/notifications") Map<String,Object> list(@AuthenticationPrincipal Actor a,@RequestParam(defaultValue="false") boolean unreadOnly,@RequestParam(defaultValue="50") int limit,@RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,@RequestParam(required=false) UUID beforeId) { return service.list(a,unreadOnly,limit,beforeTime,beforeId); }
    @GetMapping("/notifications/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.get(a,id); }
    @PostMapping("/notifications/{id}/read") Map<String,Object> read(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.mark(a,id,false); }
    @PostMapping("/notifications/{id}/acknowledge") Map<String,Object> acknowledge(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.mark(a,id,true); }
    @GetMapping("/push-endpoints") List<Map<String,Object>> endpoints(@AuthenticationPrincipal Actor a) { return service.endpoints(a); }
    @PostMapping("/push-endpoints") @ResponseStatus(HttpStatus.CREATED) Map<String,Object> register(@AuthenticationPrincipal Actor a,@Valid @RequestBody Endpoint r) { return service.registerEndpoint(a,r.platform(),r.token()); }
    @DeleteMapping("/push-endpoints/{id}") @ResponseStatus(HttpStatus.NO_CONTENT) void remove(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { service.removeEndpoint(a,id); }
}
