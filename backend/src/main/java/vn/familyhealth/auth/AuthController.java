package vn.familyhealth.auth;

import java.util.Map;
import jakarta.validation.Valid;
import jakarta.validation.constraints.*;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;

@RestController @RequestMapping("/api/auth")
public class AuthController {
    private final AuthService auth;
    public AuthController(AuthService auth) { this.auth=auth; }
    public record Registration(@NotBlank @Email @Size(max=254) String email,@NotBlank @Size(min=12,max=72) String password,@NotBlank @Size(max=120) String displayName) {}
    public record Login(@NotBlank @Email @Size(max=254) String email,@NotBlank @Size(max=72) String password) {}
    public record Update(@NotBlank @Size(max=120) String displayName) {}
    @PostMapping("/register") @ResponseStatus(HttpStatus.CREATED)
    Map<String,Object> register(@Valid @RequestBody Registration r) { return auth.register(r.email(),r.password(),r.displayName()); }
    @PostMapping("/login") Map<String,Object> login(@Valid @RequestBody Login r) { return auth.login(r.email(),r.password()); }
    @GetMapping("/me") Map<String,Object> me(@AuthenticationPrincipal Actor a) { return auth.publicUser(a.userId()); }
    @PatchMapping("/me") Map<String,Object> update(@AuthenticationPrincipal Actor a,@Valid @RequestBody Update r) { return auth.update(a,r.displayName()); }
    @PostMapping("/logout") @ResponseStatus(HttpStatus.NO_CONTENT) void logout(@AuthenticationPrincipal Actor a) { auth.logout(a); }
}
