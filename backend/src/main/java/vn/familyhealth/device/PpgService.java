package vn.familyhealth.device;

import java.io.IOException;
import java.time.*;
import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.annotation.Isolation;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import static vn.familyhealth.profile.PermissionService.Permission.VIEW_HEALTH;

@Service
public class PpgService {
    private final Db db;private final DeviceService devices;private final RawStorage storage;private final PermissionService permissions;
    public PpgService(Db db,DeviceService devices,RawStorage storage,PermissionService permissions) { this.db=db;this.devices=devices;this.storage=storage;this.permissions=permissions; }
    static long nanos(double samples,double rate) {
        double value=samples/rate*1_000_000_000d;
        if(!Double.isFinite(value) || value>Duration.ofDays(1).toNanos() || value<0) throw ApiException.bad("Độ dài PPG vượt cửa sổ một ngày.");
        return Math.round(value);
    }
    @Transactional
    public boolean ingest(UUID device,DeviceProtocol.PpgChunk m,String payloadHash) {
        devices.lockDevice(device);
        if(!Double.isFinite(m.sample_rate_hz()) || m.sample_rate_hz()<=0 || m.samples().size()!=m.sample_count() || m.start_sample_offset()>Long.MAX_VALUE-m.sample_count()) throw ApiException.bad("Metadata hoặc số mẫu PPG không hợp lệ.");
        byte[] raw=PpgCodec.encode(m.samples());if(!PpgCodec.checksum(raw).equals(m.checksum())) throw ApiException.bad("Checksum PPG không khớp.");
        var session=db.required("SELECT s.*,a.device_id,a.assigned_at,a.ended_at AS assignment_ended_at FROM monitoring_sessions s JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE s.session_id=:id",params("id",m.session_id()));
        if(!device.equals(session.get("device_id"))) throw ApiException.bad("PPG không thuộc thiết bị của phiên.");
        var start=DeviceService.stamp(m.measured_start_at());var last=start.plusNanos(nanos(m.sample_count()-1,m.sample_rate_hz()));
        if(start.isBefore(DeviceService.time(session.get("started_at"))) || start.isBefore(DeviceService.time(session.get("assigned_at"))) || start.isBefore(devices.now().minusDays(1)) || last.isAfter(devices.now().plusSeconds(5)) ||
            (session.get("ended_at")!=null && last.isAfter(DeviceService.time(session.get("ended_at")))) || (session.get("assignment_ended_at")!=null && last.isAfter(DeviceService.time(session.get("assignment_ended_at"))))) throw ApiException.bad("Thời gian PPG nằm ngoài phiên/gán hiệu lực.");
        var existingRecording=db.one("SELECT * FROM ppg_recordings WHERE recording_id=:id FOR UPDATE",params("id",m.recording_id()));
        var recordingStart=DeviceService.stamp(m.measured_start_at().minusNanos(nanos(m.start_sample_offset(),m.sample_rate_hz())));
        if(existingRecording.isEmpty()) {
            if(m.chunk_sequence()>128) throw ApiException.bad("Khoảng thiếu PPG quá lớn; cần phát lại từ chunk đầu.");
            if(recordingStart.isBefore(DeviceService.time(session.get("started_at")))) throw ApiException.bad("Điểm bắt đầu recording nằm ngoài phiên.");
            db.update("INSERT INTO ppg_recordings(recording_id,session_id,sample_rate_hz,start_time) VALUES (:id,:session,:rate,:start)",params("id",m.recording_id(),"session",m.session_id(),"rate",m.sample_rate_hz(),"start",recordingStart));
        } else {
            var r=existingRecording.get();
            if(!m.session_id().equals(r.get("session_id")) || Double.compare(((Number)r.get("sample_rate_hz")).doubleValue(),m.sample_rate_hz())!=0 || Math.abs(Duration.between(DeviceService.time(r.get("start_time")),recordingStart).toNanos())>1_000_000)
                throw ApiException.bad("Recording ID, sample rate hoặc mốc thời gian PPG không nhất quán.");
            if(r.get("last_chunk_sequence")!=null && m.chunk_sequence()>((Number)r.get("last_chunk_sequence")).longValue()) throw ApiException.bad("Chunk vượt manifest kết thúc.");
        }
        var duplicate=db.one("SELECT * FROM ppg_chunks WHERE recording_id=:recording AND chunk_sequence=:seq",params("recording",m.recording_id(),"seq",m.chunk_sequence()));
        if(duplicate.isPresent() && !"MISSING".equals(duplicate.get().get("storage_state"))) {
            if(!payloadHash.equals(duplicate.get().get("payload_hash"))) throw ApiException.conflict("Chunk đã tồn tại với nội dung khác.");return false;
        }
        long end=m.start_sample_offset()+m.sample_count();
        if(m.is_final()) {
            if(m.total_sample_count()==null || m.total_sample_count()!=end) throw ApiException.bad("Manifest cần tổng mẫu khớp điểm cuối chunk.");
            var r=db.required("SELECT * FROM ppg_recordings WHERE recording_id=:id",params("id",m.recording_id()));
            if((r.get("last_chunk_sequence")!=null && ((Number)r.get("last_chunk_sequence")).longValue()!=m.chunk_sequence()) || db.exists("SELECT chunk_id FROM ppg_chunks WHERE recording_id=:id AND (chunk_sequence>:seq OR (storage_state='STORED' AND start_sample_offset+sample_count>:end))",params("id",m.recording_id(),"seq",m.chunk_sequence(),"end",end))) throw ApiException.bad("Manifest xung đột với các chunk đã nhận.");
            db.update("UPDATE ppg_recordings SET last_chunk_sequence=:seq,expected_sample_count=:count WHERE recording_id=:id",params("seq",m.chunk_sequence(),"count",end,"id",m.recording_id()));
        } else if(m.total_sample_count()!=null) throw ApiException.bad("Tổng mẫu chỉ gửi trong chunk kết thúc.");
        var manifest=db.required("SELECT expected_sample_count FROM ppg_recordings WHERE recording_id=:id",params("id",m.recording_id()));
        if(manifest.get("expected_sample_count")!=null && end>((Number)manifest.get("expected_sample_count")).longValue()) throw ApiException.bad("Mẫu vượt manifest.");
        if(db.exists("SELECT chunk_id FROM ppg_chunks WHERE recording_id=:id AND storage_state='STORED' AND ((chunk_sequence<:seq AND start_sample_offset+sample_count>:start) OR (chunk_sequence>:seq AND start_sample_offset<:end))",params("id",m.recording_id(),"seq",m.chunk_sequence(),"start",m.start_sample_offset(),"end",end))) throw ApiException.conflict("Khoảng mẫu PPG chồng lấn hoặc sai thứ tự.");
        long max=db.count("SELECT COALESCE(MAX(chunk_sequence),-1) FROM ppg_chunks WHERE recording_id=:id",params("id",m.recording_id()));
        if(m.chunk_sequence()-max>129) throw ApiException.bad("Khoảng thiếu PPG quá lớn; cần phát lại các chunk trước.");
        for(long gap=max+1;gap<m.chunk_sequence();gap++) db.update("INSERT INTO ppg_chunks(chunk_id,recording_id,chunk_sequence,sample_count,storage_state) VALUES (:id,:r,:seq,0,'MISSING')",params("id",UUID.randomUUID(),"r",m.recording_id(),"seq",gap));
        final String reference;
        try { reference=storage.store(raw); } catch(IOException e) { throw new ApiException(503,"RAW_STORAGE_UNAVAILABLE","Kho raw chưa sẵn sàng; thiết bị cần gửi lại chunk."); }
        UUID chunk=duplicate.map(r->Db.uuid(r,"chunk_id")).orElseGet(UUID::randomUUID);
        if(duplicate.isEmpty()) db.update("INSERT INTO ppg_chunks(chunk_id,recording_id,chunk_sequence,sample_count,storage_state) VALUES (:id,:r,:seq,0,'PENDING')",params("id",chunk,"r",m.recording_id(),"seq",m.chunk_sequence()));
        db.update("UPDATE ppg_chunks SET start_sample_offset=:offset,sample_count=:count,measured_start_at=:at,checksum=:checksum,storage_ref=:ref,storage_state='STORED',payload_hash=:hash WHERE chunk_id=:id",params("offset",m.start_sample_offset(),"count",m.sample_count(),"at",start,"checksum",m.checksum(),"ref",reference,"hash",payloadHash,"id",chunk));
        db.update("UPDATE ppg_recordings SET total_sample_count=(SELECT COALESCE(SUM(sample_count),0) FROM ppg_chunks WHERE recording_id=:id AND storage_state='STORED') WHERE recording_id=:id",params("id",m.recording_id()));return true;
    }
    // All navigation and completeness information uses the same snapshot as the visible chunks.
    @Transactional(readOnly=true, isolation=Isolation.REPEATABLE_READ)
    public Map<String,Object> page(Actor actor, UUID profile, UUID session, UUID recording,
                                   Long after, Long before, int limit) {
        permissions.require(actor.userId(),profile,VIEW_HEALTH);
        if(limit<1 || limit>100 || (after!=null && before!=null) ||
                (after!=null && after<0) || (before!=null && before<0) ||
                (recording==null && (before!=null || after!=null)))
            throw ApiException.bad("Trang tín hiệu hoặc vị trí khối không hợp lệ.");
        var args=params("profile",profile,"session",session,"recording",recording,"limit",limit);
        var selected=db.one("""
            WITH ordered AS (
                SELECT r.*, lag(r.recording_id) OVER w AS previous_recording_id,
                       lead(r.recording_id) OVER w AS next_recording_id,
                       row_number() OVER w AS recording_number, count(*) OVER () AS recording_count
                FROM ppg_recordings r JOIN monitoring_sessions s ON s.session_id=r.session_id
                JOIN device_assignments a ON a.assignment_id=s.assignment_id
                WHERE a.profile_id=:profile AND s.session_id=:session
                WINDOW w AS (ORDER BY r.start_time,r.recording_id)
            )
            SELECT * FROM ordered WHERE
            """ + (recording==null ? "recording_number=1" : "recording_id=:recording"),args);
        if(selected.isEmpty()) {
            if(recording!=null) throw ApiException.missing();
            return Map.of("recording_count",0,"chunks",List.of());
        }
        var result=selected.get();
        args.put("recording",result.get("recording_id"));
        var summary=db.required("""
            SELECT count(*) AS chunks, min(chunk_sequence) AS first_seq, max(chunk_sequence) AS last_seq,
                   count(*) FILTER (WHERE storage_state <> 'STORED') AS gaps
            FROM ppg_chunks WHERE recording_id=:recording
            """,args);
        long count=((Number)summary.get("chunks")).longValue();
        long gaps=((Number)summary.get("gaps")).longValue();
        boolean manifest=result.get("last_chunk_sequence")!=null;
        boolean complete=manifest && count>0 && gaps==0 && Long.valueOf(0).equals(summary.get("first_seq"))
                && result.get("last_chunk_sequence").equals(summary.get("last_seq"))
                && count-1==((Number)summary.get("last_seq")).longValue()
                && result.get("total_sample_count").equals(result.get("expected_sample_count"));
        result.put("completeness",complete?"COMPLETE":gaps>0?"MISSING_CHUNKS":manifest?"INCONSISTENT":"UNVERIFIED");
        result.put("chunk_count",count);
        result.put("unavailable_chunks",gaps);
        result.put("encoding","RED_IR_U32_BE");
        args.put("cursor",before!=null?before:after);
        String range=before!=null?" AND chunk_sequence<:cursor":after!=null?" AND chunk_sequence>:cursor":"";
        var chunks=db.rows("""
            SELECT chunk_id,chunk_sequence,start_sample_offset,
                   CASE WHEN storage_state='MISSING' THEN NULL ELSE sample_count END AS sample_count,
                   measured_start_at,checksum,storage_state
            FROM ppg_chunks WHERE recording_id=:recording
            """ + range + " ORDER BY chunk_sequence " + (before==null?"ASC":"DESC") + " LIMIT :limit",args);
        if(before!=null) Collections.reverse(chunks);
        if(chunks.isEmpty() && (before!=null || after!=null))
            throw ApiException.bad("Không có khối ở vị trí này. Hãy tải lại phiên đo.");
        result.put("chunks",chunks);
        result.put("has_previous",!chunks.isEmpty() && !chunks.getFirst().get("chunk_sequence").equals(summary.get("first_seq")));
        result.put("has_next",!chunks.isEmpty() && !chunks.getLast().get("chunk_sequence").equals(summary.get("last_seq")));
        return result;
    }

    // Compatibility response for clients expecting a complete list. Never silently truncate it.
    @Transactional(readOnly=true, isolation=Isolation.REPEATABLE_READ)
    public List<Map<String,Object>> recordings(Actor a,UUID profile,UUID session) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        var args=params("profile",profile,"session",session);
        var recordings=db.rows("SELECT r.* FROM ppg_recordings r JOIN monitoring_sessions s ON s.session_id=r.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE a.profile_id=:profile AND s.session_id=:session ORDER BY r.start_time,r.recording_id LIMIT 101",args);
        if(recordings.size()>100 || (!recordings.isEmpty() && db.exists("""
            SELECT 1 FROM ppg_chunks c JOIN ppg_recordings r ON c.recording_id=r.recording_id
            WHERE r.session_id=:session LIMIT 1 OFFSET 500
            """,args))) throw new ApiException(409,"PPG_PAGE_REQUIRED","Phiên dài. Hãy dùng giao diện PPG có phân trang.");
        return recordings.stream().map(r->{
            var chunks=db.rows("SELECT chunk_id,chunk_sequence,start_sample_offset,sample_count,measured_start_at,checksum,storage_state FROM ppg_chunks WHERE recording_id=:id ORDER BY chunk_sequence",params("id",r.get("recording_id")));
            for(var c:chunks) if("MISSING".equals(c.get("storage_state"))) c.put("sample_count",null);
            boolean all=chunks.stream().allMatch(c->"STORED".equals(c.get("storage_state")));
            boolean manifest=r.get("last_chunk_sequence")!=null;
            boolean complete=manifest && all && chunks.size()==((Number)r.get("last_chunk_sequence")).longValue()+1 && r.get("total_sample_count").equals(r.get("expected_sample_count"));
            r.put("completeness",complete?"COMPLETE":!all?"MISSING_CHUNKS":manifest?"INCONSISTENT":"UNVERIFIED");r.put("chunks",chunks);r.put("encoding","RED_IR_U32_BE");return r;
        }).toList();
    }
    @Transactional
    public Map<String,Object> samples(Actor a,UUID profile,UUID chunk) {
        permissions.require(a.userId(),profile,VIEW_HEALTH);
        var row=db.required("SELECT c.* FROM ppg_chunks c JOIN ppg_recordings r ON r.recording_id=c.recording_id JOIN monitoring_sessions s ON s.session_id=r.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE c.chunk_id=:id AND a.profile_id=:profile",params("id",chunk,"profile",profile));
        if(!"STORED".equals(row.get("storage_state"))) throw ApiException.conflict("Chunk thiếu hoặc chưa lưu thành công.");
        try {
            byte[] bytes=storage.read(row.get("storage_ref").toString());
            if(!PpgCodec.checksum(bytes).equals(row.get("checksum")) || bytes.length!=((Number)row.get("sample_count")).intValue()*8) throw new IOException("Stored chunk checksum mismatch");
            return Map.of("chunk_id",chunk,"checksum",row.get("checksum"),"samples",PpgCodec.decode(bytes));
        } catch(IOException e) { throw new ApiException(503,"RAW_STORAGE_UNAVAILABLE","File PPG thiếu hoặc kiểm tra toàn vẹn thất bại."); }
    }
}
