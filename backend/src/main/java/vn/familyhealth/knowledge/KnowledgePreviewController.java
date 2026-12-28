package vn.familyhealth.knowledge;

import java.io.IOException;
import java.util.*;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/knowledge/documents/{id}/preview")
public class KnowledgePreviewController {
    private final KnowledgePreview preview;
    public KnowledgePreviewController(KnowledgePreview preview) { this.preview=preview; }
    @GetMapping Map<String,Object> metadata(@AuthenticationPrincipal Actor a,@PathVariable UUID id) throws IOException { return preview.metadata(a,id); }
    @GetMapping("/pages/{page}") ResponseEntity<byte[]> page(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@PathVariable int page) throws IOException { return ResponseEntity.ok().contentType(MediaType.IMAGE_PNG).cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff").body(preview.page(a,id,page)); }
}
