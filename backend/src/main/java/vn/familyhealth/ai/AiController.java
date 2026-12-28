package vn.familyhealth.ai;

import java.time.OffsetDateTime;
import java.util.*;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import vn.familyhealth.auth.Actor;

@RestController @RequestMapping("/api/ai/conversations")
public class AiController {
    private final ConversationService conversations;private final AiGateway ai;
    public AiController(ConversationService conversations,AiGateway ai) { this.conversations=conversations;this.ai=ai; }
    public record Chat(String question,List<UUID> profileIds) {}
    public record Archive(boolean archived) {}
    @GetMapping Map<String,Object> list(@AuthenticationPrincipal Actor a,@RequestParam(defaultValue="50") int limit,@RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,@RequestParam(required=false) UUID beforeId) { return conversations.list(a,limit,beforeTime,beforeId); }
    @PostMapping @ResponseStatus(HttpStatus.CREATED) Map<String,Object> create(@AuthenticationPrincipal Actor a) { return conversations.create(a); }
    @PatchMapping("/{id}") @ResponseStatus(HttpStatus.NO_CONTENT) void archive(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@RequestBody Archive r) { conversations.archive(a,id,r.archived()); }
    @DeleteMapping("/{id}") @ResponseStatus(HttpStatus.NO_CONTENT) void delete(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { conversations.delete(a,id); }
    @GetMapping("/{id}/messages") Map<String,Object> messages(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,@RequestParam(required=false) UUID beforeId,@RequestParam(defaultValue="50") int limit) { return conversations.messages(a,id,beforeTime,beforeId,limit); }
    @PostMapping("/{id}/messages") Map<String,Object> chat(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@RequestHeader("Authorization") String authorization,@RequestBody Chat r) {
        ai.requireEnabled();var turn=conversations.begin(a,id,r.question(),r.profileIds());
        try { var reply=ai.answer(authorization,r.question(),turn.profiles(),turn.history());return conversations.complete(a,id,turn,reply); }
        catch(RuntimeException e) { conversations.fail(a,id,turn.messageId());throw e; }
    }
}
