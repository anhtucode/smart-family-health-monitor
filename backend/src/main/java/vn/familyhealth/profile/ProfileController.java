package vn.familyhealth.profile;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api")
public class ProfileController {
    private final ProfileService service;
    public ProfileController(ProfileService service) { this.service=service; }
    public record Create(@NotBlank @Size(max=120) String fullName,UUID linkedUserId) {}
    public record Name(@NotBlank @Size(max=120) String fullName) {}
    public record Link(@NotNull UUID familyId) {}
    public record Grant(@NotBlank @Email @Size(max=254) String viewerEmail,@NotNull Boolean canViewHealth,@NotNull Boolean canReceiveAlert,@NotNull Boolean canManageAlert,@NotNull Boolean canManageProfile,@NotNull Boolean canManageDevice) {
        public ProfileService.Access command() { return new ProfileService.Access(viewerEmail,canViewHealth,canReceiveAlert,canManageAlert,canManageProfile,canManageDevice); }
    }
    @GetMapping("/profiles") List<Map<String,Object>> list(@AuthenticationPrincipal Actor a) { return service.list(a); }
    @PostMapping("/profiles") @ResponseStatus(HttpStatus.CREATED) Map<String,Object> create(@AuthenticationPrincipal Actor a,@Valid @RequestBody Create r) { return service.create(a,r.fullName(),r.linkedUserId()); }
    @GetMapping("/profiles/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.get(a,id); }
    @PatchMapping("/profiles/{id}") Map<String,Object> update(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Name r) { return service.update(a,id,r.fullName()); }
    @PostMapping("/profiles/{id}/families") @ResponseStatus(HttpStatus.NO_CONTENT) void link(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Link r) { service.linkFamily(a,id,r.familyId()); }
    @GetMapping("/families/{id}/profiles") List<Map<String,Object>> inFamily(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.inFamily(a,id); }
    @GetMapping("/profiles/{id}/permissions") Map<String,Object> permissions(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.check(a,id); }
    @GetMapping("/profiles/{id}/grants") List<Map<String,Object>> grants(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.grants(a,id); }
    @PutMapping("/profiles/{id}/grants") Map<String,Object> grant(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Grant r) { return service.grant(a,id,r.command()); }
    @DeleteMapping("/profiles/{id}/grants/{viewer}") @ResponseStatus(HttpStatus.NO_CONTENT) void revoke(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@PathVariable UUID viewer) { service.revoke(a,id,viewer); }
}
