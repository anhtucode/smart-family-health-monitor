package vn.familyhealth.device;

import java.io.*;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.util.UUID;
import org.slf4j.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.*;

/** Private filesystem adapter. Storage references never come from the caller. */
@Component
public class RawStorage {
    private static final Logger LOG=LoggerFactory.getLogger(RawStorage.class);
    private final Path root;
    public RawStorage(@Value("${app.storage.raw-root:.runtime/raw}") String directory) { root=Path.of(directory).toAbsolutePath().normalize(); }
    public String store(byte[] bytes) throws IOException {
        if(!TransactionSynchronizationManager.isActualTransactionActive()) throw new IllegalStateException("Raw writes require a database transaction");
        Files.createDirectories(root);String key=UUID.randomUUID()+".bin";Path target=resolve(key);
        boolean created=false;
        try(var channel=FileChannel.open(target,StandardOpenOption.CREATE_NEW,StandardOpenOption.WRITE)) {
            created=true;
            var buffer=ByteBuffer.wrap(bytes);while(buffer.hasRemaining()) channel.write(buffer);channel.force(true);
        } catch(IOException e) { if(created) Files.deleteIfExists(target);throw e; }
        TransactionSynchronizationManager.registerSynchronization(new TransactionSynchronization() {
            @Override public void afterCompletion(int status) {
                if(status!=STATUS_COMMITTED) try { Files.deleteIfExists(target); } catch(IOException e) { LOG.warn("Raw rollback cleanup failed; storage reconciliation required"); }
            }
        });return key;
    }
    public byte[] read(String key) throws IOException {
        Path target=resolve(key);
        if(Files.size(target)>32768) throw new IOException("Raw chunk exceeds maximum size");
        return Files.readAllBytes(target);
    }
    private Path resolve(String key) {
        if(key==null || !key.matches("[a-f0-9-]{36}\\.bin")) throw new IllegalArgumentException("Invalid internal storage reference");
        Path target=root.resolve(key).normalize();if(!target.getParent().equals(root)) throw new IllegalArgumentException("Invalid storage path");return target;
    }
}
