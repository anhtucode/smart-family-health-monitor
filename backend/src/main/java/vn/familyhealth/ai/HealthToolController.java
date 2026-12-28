package vn.familyhealth.ai;

import java.util.Map;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/ai/tools")
public class HealthToolController {
    private final HealthToolService tools;
    public HealthToolController(HealthToolService tools) { this.tools=tools; }
    @PostMapping("/{tool}") Map<String,Object> execute(@AuthenticationPrincipal Actor a,@PathVariable HealthToolService.Tool tool,@RequestBody HealthToolService.Request request) { return tools.execute(a,tool,request); }
}
