package vn.familyhealth.knowledge;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.security.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.*;

@Component
public class KnowledgeStorage {
    public static final int MAX_BYTES=10*1024*1024;
    private final Path root;
    public KnowledgeStorage(@Value("${app.storage.knowledge-root:.runtime/knowledge}") String root) { this.root=Path.of(root).toAbsolutePath().normalize(); }
    public static String sha(byte[] data) { try { return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(data)); } catch(NoSuchAlgorithmException e) { throw new IllegalStateException(e); } }
    public String store(byte[] data) throws IOException {
        if(!TransactionSynchronizationManager.isActualTransactionActive()) throw new IllegalStateException("Knowledge writes require a database transaction");
        if(data.length==0 || data.length>MAX_BYTES) throw new IOException("Document exceeds size limit");
        Files.createDirectories(root);String key=UUID.randomUUID()+".bin";Path target=resolve(key);boolean created=false;
        try(var file=FileChannel.open(target,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE)) {
            created=true;var buffer=ByteBuffer.wrap(data);while(buffer.hasRemaining()) file.write(buffer);file.force(true);
        } catch(IOException e) { if(created) Files.deleteIfExists(target);throw e; }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCompletion(int status) {
                if(status!=STATUS_COMMITTED) try { Files.deleteIfExists(target); } catch(IOException e) { org.slf4j.LoggerFactory.getLogger(KnowledgeStorage.class).warn("Knowledge rollback cleanup failed; reconciliation required"); }
            }
        });return key;
    }
    public byte[] read(String key,String hash,long expectedBytes) throws IOException {
        Path target=resolve(key);if(expectedBytes<1 || expectedBytes>MAX_BYTES || Files.size(target)!=expectedBytes || Files.isSymbolicLink(target)) throw new IOException("Document integrity mismatch");
        byte[] data=Files.readAllBytes(target);if(data.length!=expectedBytes || !sha(data).equals(hash)) throw new IOException("Document integrity mismatch");return data;
    }
    private Path resolve(String key) {
        if(key==null || !key.matches("[a-f0-9-]{36}\\.bin")) throw new IllegalArgumentException("Invalid private document reference");
        Path file=root.resolve(key).normalize();if(!file.getParent().equals(root)) throw new IllegalArgumentException("Invalid document path");return file;
    }
}
