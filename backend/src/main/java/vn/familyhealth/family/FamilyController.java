package vn.familyhealth.family;

import java.util.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/families")
public class FamilyController {
    private final FamilyService service;
    public FamilyController(FamilyService service) { this.service=service; }
    public record Name(@NotBlank @Size(max=120) String name) {}
    public record Invite(@NotBlank @Email @Size(max=254) String email) {}
    public record Accept(@NotBlank @Size(max=64) String token) {}
    public record ChangeRole(@NotNull FamilyService.Role role) {}
    @GetMapping List<Map<String,Object>> list(@AuthenticationPrincipal Actor a) { return service.list(a); }
    @PostMapping @ResponseStatus(HttpStatus.CREATED) Map<String,Object> create(@AuthenticationPrincipal Actor a,@Valid @RequestBody Name r) { return service.create(a,r.name()); }
    @GetMapping("/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.get(a,id); }
    @PatchMapping("/{id}") Map<String,Object> rename(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Name r) { return service.rename(a,id,r.name()); }
    @GetMapping("/{id}/members") List<Map<String,Object>> members(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return service.members(a,id); }
    @PostMapping("/{id}/invitations") @ResponseStatus(HttpStatus.CREATED) Map<String,Object> invite(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@Valid @RequestBody Invite r) { return service.invite(a,id,r.email()); }
    @PostMapping("/invitations/accept") Map<String,Object> accept(@AuthenticationPrincipal Actor a,@Valid @RequestBody Accept r) { return service.accept(a,r.token()); }
    @PutMapping("/{id}/members/{userId}/role") @ResponseStatus(HttpStatus.NO_CONTENT) void role(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@PathVariable UUID userId,@Valid @RequestBody ChangeRole r) { service.changeRole(a,id,userId,r.role()); }
    @PostMapping("/{id}/leave") @ResponseStatus(HttpStatus.NO_CONTENT) void leave(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { service.leave(a,id); }
}
