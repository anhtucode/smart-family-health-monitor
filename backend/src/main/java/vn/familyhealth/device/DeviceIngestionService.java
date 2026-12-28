package vn.familyhealth.device;

import java.util.*;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;
import vn.familyhealth.alert.AlertEngine;

@Service
public class DeviceIngestionService {
    private final Db db;private final DeviceService devices;private final DeviceCommandService commands;private final AlertEngine alerts;
    public DeviceIngestionService(Db db,DeviceService devices,DeviceCommandService commands,AlertEngine alerts) { this.db=db;this.devices=devices;this.commands=commands;this.alerts=alerts; }
    @Transactional
    public void status(UUID device,DeviceProtocol.Status status) {
        var d=devices.lockDevice(device);
        if("OFFLINE".equals(status.connection_state())) {
            // A previous connection's delayed Last Will cannot disconnect a newer connection.
            if(status.connection_id().equals(d.get("connection_id"))) commands.offline(device);
            return;
        }
        var at=status.occurred_at()==null?null:DeviceService.stamp(status.occurred_at());
        if(at==null || at.isBefore(devices.now().minusSeconds(5)) || at.isAfter(devices.now().plusSeconds(5))) throw ApiException.bad("Heartbeat đã cũ hoặc thời gian không hợp lệ.");
        if(d.get("last_status_at")!=null && !at.isAfter(DeviceService.time(d.get("last_status_at")))) return;
        // A new transport connection has no in-memory monitoring context after reboot/reconnect.
        // Do not leave a previous ACTIVE session looking live if its Last Will arrived late.
        if(d.get("connection_id")!=null && !status.connection_id().equals(d.get("connection_id"))) commands.offline(device);
        db.update("UPDATE devices SET connection_state='ONLINE',connection_id=:connection,last_status_at=:at,last_seen_at=:now,last_connected_at=CASE WHEN connection_id IS DISTINCT FROM :connection THEN :now ELSE last_connected_at END,firmware_version=:version WHERE device_id=:id",
            params("connection",status.connection_id(),"at",at,"now",devices.now(),"version",status.firmware_version(),"id",device));
        for(var a:db.rows("SELECT profile_id FROM device_assignments WHERE device_id=:id AND ended_at IS NULL",params("id",device))) alerts.online(Db.uuid(a,"profile_id"));
    }
    @Transactional
    public boolean measurement(UUID device,DeviceProtocol.Measurement m,String hash) {
        devices.lockDevice(device);
        finiteMetric(m.heart_rate(),true);finiteMetric(m.spo2(),false);
        if("VALID".equals(m.quality()) && (!m.contact_detected() || m.heart_rate()==null || m.spo2()==null)) throw ApiException.bad("Số đo VALID cần tiếp xúc và đủ chỉ số.");
        var session=db.required("SELECT s.*,a.device_id,a.profile_id,a.assigned_at,a.ended_at AS assignment_ended_at FROM monitoring_sessions s JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE s.session_id=:id",params("id",m.session_id()));
        if(!device.equals(session.get("device_id")) || !m.assignment_id().equals(session.get("assignment_id"))) throw ApiException.bad("Số đo không thuộc gán thiết bị của phiên.");
        var at=DeviceService.stamp(m.measured_at());
        if(at.isAfter(devices.now().plusSeconds(5)) || at.isBefore(devices.now().minusDays(1)) ||
            at.isBefore(DeviceService.time(session.get("started_at"))) || at.isBefore(DeviceService.time(session.get("assigned_at"))) ||
            (session.get("ended_at")!=null && at.isAfter(DeviceService.time(session.get("ended_at")))) ||
            (session.get("assignment_ended_at")!=null && at.isAfter(DeviceService.time(session.get("assignment_ended_at"))))) throw ApiException.bad("Số đo nằm ngoài thời gian hiệu lực của phiên/gán hoặc cửa sổ nhận dữ liệu.");
        var duplicate=db.one("SELECT payload_hash FROM health_measurements WHERE device_id=:device AND session_id=:session AND sequence_no=:sequence",params("device",device,"session",m.session_id(),"sequence",m.sequence_no()));
        if(duplicate.isPresent()) {
            if(!hash.equals(duplicate.get().get("payload_hash"))) throw ApiException.conflict("Sequence đã tồn tại với nội dung khác.");
            return false;
        }
        UUID id=UUID.randomUUID();db.update("INSERT INTO health_measurements(measurement_id,session_id,device_id,message_id,sequence_no,measured_at,received_at,heart_rate,spo2,quality,contact_detected,payload_hash) VALUES (:id,:session,:device,:message,:sequence,:at,:now,:hr,:spo2,:quality,:contact,:hash)",
            params("id",id,"session",m.session_id(),"device",device,"message",m.message_id(),"sequence",m.sequence_no(),"at",at,"now",devices.now(),"hr",m.heart_rate(),"spo2",m.spo2(),"quality",m.quality(),"contact",m.contact_detected(),"hash",hash));
        alerts.measurement(id);
        return true;
    }
    private void finiteMetric(Double value,boolean heartRate) {
        if(value!=null && (!Double.isFinite(value) || (heartRate?value<=0:value<0 || value>100))) throw ApiException.bad("Chỉ số ngoài miền giá trị kỹ thuật.");
    }
}
