package vn.familyhealth.device;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api")
public class DeviceController {
    private final DeviceService service;
    public DeviceController(DeviceService service) { this.service=service; }
    public record Claim(@NotBlank @Size(max=100) String token) {}
    public record Assign(@NotNull UUID profileId) {}
    @GetMapping("/devices") List<Map<String,Object>> devices(@AuthenticationPrincipal Actor a) { return service.owned(a); }
    @PostMapping("/devices/claim") Map<String,Object> claim(@AuthenticationPrincipal Actor a,@Valid @RequestBody Claim r) { return service.claim(a,r.token()); }
    @PostMapping("/devices/{id}/assignments") @ResponseStatus(HttpStatus.CREATED) Map<String,Object> assign(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Assign r) { return service.assign(a,id,r.profileId()); }
    @DeleteMapping("/devices/{id}/assignment") @ResponseStatus(HttpStatus.NO_CONTENT) void unassign(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { service.unassign(a,id); }
    @GetMapping("/profiles/{id}/monitoring") Map<String,Object> status(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.status(a,id); }
    @GetMapping("/profiles/{id}/device-management") Map<String,Object> managementStatus(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.managementStatus(a,id); }
    @PostMapping("/profiles/{id}/monitoring/start") @ResponseStatus(HttpStatus.ACCEPTED) Map<String,Object> start(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.command(a,id,"START"); }
    @PostMapping("/profiles/{id}/monitoring/stop") @ResponseStatus(HttpStatus.ACCEPTED) Map<String,Object> stop(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.command(a,id,"STOP"); }
    @GetMapping("/monitoring/commands/{id}") Map<String,Object> command(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.commandStatus(a,id); }
}
