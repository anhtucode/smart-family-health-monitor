package vn.familyhealth.knowledge;

import java.io.IOException;
import java.util.*;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import vn.familyhealth.shared.ApiException;

@Component @ConditionalOnProperty(name="app.knowledge.jobs-enabled",havingValue="true",matchIfMissing=true)
public class KnowledgeIndexJobs {
    private final KnowledgeService documents;private final KnowledgeStorage storage;private final DocumentParser parser;private final KnowledgeEmbeddingGateway embedding;
    public KnowledgeIndexJobs(KnowledgeService documents,KnowledgeStorage storage,DocumentParser parser,KnowledgeEmbeddingGateway embedding) { this.documents=documents;this.storage=storage;this.parser=parser;this.embedding=embedding; }
    @Scheduled(fixedDelay=3000,initialDelay=5000) public void poll() { documents.claimIndex().ifPresent(this::process); }
    public void process(KnowledgeService.IndexJob job) {
        try {
            documents.checkJob(job);var chunks=parser.parse(storage.read(job.storage(),job.hash(),job.bytes()),job.media());var vectors=new ArrayList<List<Double>>();
            for(int start=0;start<chunks.size();start+=16) {
                documents.checkJob(job);var batch=chunks.subList(start,Math.min(start+16,chunks.size()));
                vectors.addAll(embedding.embed(batch.stream().map(DocumentParser.Chunk::content).toList(),documents.embeddingModel(),documents.embeddingDimensions()));
            }
            documents.completeIndex(job,chunks,vectors);
        } catch(IOException e) { documents.failIndex(job,"INVALID_DOCUMENT_OR_STORAGE"); }
        catch(ApiException e) { documents.failIndex(job,e.status()==401 || e.status()==403?"ACCESS_REVOKED":"EMBEDDING_OR_JOB_UNAVAILABLE"); }
        catch(RuntimeException e) { documents.failIndex(job,"INDEX_FAILED"); }
    }
}
