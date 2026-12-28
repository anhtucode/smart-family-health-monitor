package vn.familyhealth.knowledge;

import java.util.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.*;
import vn.familyhealth.shared.ApiException;

@RestController @RequestMapping("/api/knowledge/sources")
public class KnowledgeSourceController {
    public record Sources(List<UUID> chunk_ids) {}
    private final CitationService citations;private final AuthService auth;
    public KnowledgeSourceController(CitationService citations,AuthService auth) { this.citations=citations;this.auth=auth; }
    @PostMapping("/check") Map<String,Object> check(@AuthenticationPrincipal Actor a,@RequestBody Sources sources) {
        if(auth.currentSession(a.userId(),a.sessionId()).isEmpty()) throw ApiException.unauthorized();return Map.of("items",citations.check(sources.chunk_ids()));
    }
}
