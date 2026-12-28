package vn.familyhealth.health;

import java.time.OffsetDateTime;
import java.util.*;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/profiles/{profile}/statistics")
public class HealthQueryController {
    private final HealthQueryService service;
    public HealthQueryController(HealthQueryService service) { this.service=service; }
    @GetMapping Map<String,Object> summary(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,
        @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
        @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to) { return service.summary(a,profile,from,to); }
    @GetMapping("/buckets") Map<String,Object> buckets(@AuthenticationPrincipal Actor a,@PathVariable UUID profile,
        @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime from,
        @RequestParam @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime to,
        @RequestParam(defaultValue="HOUR") HealthQueryService.Bucket bucket) { return service.buckets(a,profile,from,to,bucket); }
}
