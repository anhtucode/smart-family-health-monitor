package vn.familyhealth.device;

import java.util.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/profiles/{profile}/ppg")
public class PpgController {
    private final PpgService service;
    public PpgController(PpgService service) { this.service=service; }
    @GetMapping("/page")
    Map<String,Object> page(@AuthenticationPrincipal Actor actor, @PathVariable UUID profile,
            @RequestParam UUID sessionId, @RequestParam(required=false) UUID recordingId,
            @RequestParam(required=false) Long afterSequence, @RequestParam(required=false) Long beforeSequence,
            @RequestParam(defaultValue="25") int limit) {
        return service.page(actor,profile,sessionId,recordingId,afterSequence,beforeSequence,limit);
    }
    @GetMapping("/recordings") List<Map<String,Object>> recordings(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@RequestParam UUID sessionId) { return service.recordings(a,profile,sessionId); }
    @GetMapping("/chunks/{chunk}/samples") Map<String,Object> samples(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,@PathVariable UUID chunk) { return service.samples(a,profile,chunk); }
}
