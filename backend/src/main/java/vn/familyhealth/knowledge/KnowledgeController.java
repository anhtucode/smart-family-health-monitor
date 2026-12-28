package vn.familyhealth.knowledge;

import java.io.IOException;
import java.time.OffsetDateTime;
import java.util.*;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.http.*;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.shared.ApiException;

@RestController @RequestMapping("/api/knowledge")
public class KnowledgeController {
    private final KnowledgeService documents;
    public KnowledgeController(KnowledgeService documents) { this.documents=documents; }
    public record Decision(String decision) {} public record Publication(boolean effective) {}
    public record Search(String model_id,int dimensions,List<Double> embedding,int limit) {}
    @GetMapping("/documents") Map<String,Object> list(@AuthenticationPrincipal Actor a,@RequestParam(defaultValue="50") int limit,@RequestParam(required=false) @DateTimeFormat(iso=DateTimeFormat.ISO.DATE_TIME) OffsetDateTime beforeTime,@RequestParam(required=false) UUID beforeId) { return documents.list(a,limit,beforeTime,beforeId); }
    @GetMapping("/documents/{id}") Map<String,Object> get(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return documents.get(a,id); }
    @PostMapping(value="/documents",consumes=MediaType.MULTIPART_FORM_DATA_VALUE) @ResponseStatus(HttpStatus.CREATED)
    Map<String,Object> upload(@AuthenticationPrincipal Actor a,@RequestParam String title,@RequestParam String publisher,@RequestParam String version,@RequestParam(required=false) String sourceUrl,@RequestPart("file") MultipartFile file) throws IOException {
        if(!a.knowledgeAdmin()) throw ApiException.denied();
        if(file.getSize()<1 || file.getSize()>KnowledgeStorage.MAX_BYTES) throw ApiException.bad("Tài liệu tối đa 10 MiB.");
        String media;
        try {
            var type=MediaType.parseMediaType(Objects.toString(file.getContentType(),""));
            if(type.getCharset()!=null && !type.getCharset().equals(java.nio.charset.StandardCharsets.UTF_8)) throw new IllegalArgumentException();
            media=type.getType().toLowerCase(Locale.ROOT)+"/"+type.getSubtype().toLowerCase(Locale.ROOT);
        } catch(IllegalArgumentException e) { throw ApiException.bad("Loại tệp hoặc charset không hợp lệ; TXT phải là UTF-8."); }
        return documents.upload(a,title,publisher,version,sourceUrl,media,file.getBytes());
    }
    @PostMapping("/documents/{id}/review") Map<String,Object> review(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@RequestBody Decision r) { return documents.review(a,id,r.decision()); }
    @PutMapping("/documents/{id}/publication") Map<String,Object> publish(@AuthenticationPrincipal Actor a,@PathVariable UUID id,@RequestBody Publication r) { return documents.publish(a,id,r.effective()); }
    @PostMapping("/documents/{id}/index") @ResponseStatus(HttpStatus.ACCEPTED) Map<String,Object> index(@AuthenticationPrincipal Actor a,@PathVariable UUID id) { return documents.requestIndex(a,id); }
    @GetMapping("/documents/{id}/file") ResponseEntity<byte[]> file(@AuthenticationPrincipal Actor a,@PathVariable UUID id) throws IOException {
        var file=documents.file(a,id);return ResponseEntity.ok().contentType(MediaType.parseMediaType(file.media())).cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff").header(HttpHeaders.CONTENT_DISPOSITION,"attachment; filename=\""+id+(file.media().equals("application/pdf")?".pdf":".txt")+"\"").body(file.bytes());
    }
    @PostMapping("/search") Map<String,Object> search(@AuthenticationPrincipal Actor a,@RequestBody Search r) { return documents.search(a,r.model_id(),r.dimensions(),r.embedding(),r.limit()); }
}
