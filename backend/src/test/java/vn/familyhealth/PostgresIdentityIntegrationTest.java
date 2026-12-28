package vn.familyhealth;

import io.zonky.test.db.postgres.embedded.EmbeddedPostgres;
import java.io.IOException;
import java.io.UncheckedIOException;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import java.util.UUID;
import java.time.OffsetDateTime;
import org.springframework.dao.DataIntegrityViolationException;
import static org.assertj.core.api.Assertions.*;
import static vn.familyhealth.shared.Db.params;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.beans.factory.annotation.Autowired;
import vn.familyhealth.device.*;
import vn.familyhealth.simulator.DeviceSimulator;
import org.eclipse.paho.client.mqttv3.*;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import java.time.Duration;
import java.util.Map;
import static org.awaitility.Awaitility.await;
import org.springframework.context.annotation.Import;
import org.junit.jupiter.api.AfterEach;
import vn.familyhealth.alert.AlertEngine;
import vn.familyhealth.notification.*;
import vn.familyhealth.shared.Times;
import vn.familyhealth.shared.Db;
import vn.familyhealth.shared.ApiException;
import vn.familyhealth.ai.*;
import vn.familyhealth.knowledge.*;
import org.springframework.mock.web.MockMultipartFile;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.multipart;

/** Runs the same HTTP/security suite against a real PostgreSQL process, without Docker. */
@Import(AlertTestFixtures.class)
class PostgresIdentityIntegrationTest extends IdentityIntegrationTest {
    private static final EmbeddedPostgres PG=start();
    private static final TlsMqttFixture MQTT=new TlsMqttFixture();
    @Autowired DeviceService devices;
    @Autowired DeviceCommandService commands;
    @Autowired DeviceMessageRouter router;
    @Autowired MqttConnection connection;
    @Autowired DeviceProvisioningExport exports;
    @Autowired AlertTestFixtures.MutableClock testClock;
    @Autowired AlertTestFixtures.RecordingPush push;
    @Autowired PushDeliveryService deliveries;
    @Autowired AlertEngine alertEngine;
    @Autowired ConversationService conversations;
    @Autowired KnowledgeService knowledge;
    @Autowired KnowledgeStorage knowledgeStorage;
    @Autowired DocumentParser documentParser;
    @Autowired KnowledgeAdminService knowledgeAdmins;
    @AfterEach void resetTestDoubles() { testClock.reset();push.reset(); }
    private static EmbeddedPostgres start() {
        try { return EmbeddedPostgres.builder().setPort(0).start(); }
        catch(IOException e) { throw new UncheckedIOException(e); }
    }
    @DynamicPropertySource static void database(DynamicPropertyRegistry properties) {
        properties.add("spring.datasource.url",()->PG.getJdbcUrl("postgres","postgres"));
        properties.add("spring.datasource.username",()->"postgres");
        properties.add("spring.datasource.password",()->"");
        properties.add("spring.datasource.driver-class-name",()->"org.postgresql.Driver");
        properties.add("spring.flyway.locations",()->"classpath:db/migration/identity,classpath:db/migration/monitoring,classpath:db/migration/alerts,classpath:db/migration/knowledge,classpath:db/migration/postgresql");
        properties.add("app.mqtt.enabled",()->true);
        properties.add("app.mqtt.uri",MQTT::uri);
        properties.add("app.mqtt.username",()->"backend-service");
        properties.add("app.mqtt.password",()->MQTT.backendPassword);
        properties.add("app.mqtt.ca-file",()->MQTT.certificate.toString());
        properties.add("app.storage.raw-root",()->"target/raw-test/"+java.lang.management.ManagementFactory.getRuntimeMXBean().getName().replace('@','-'));
        properties.add("app.storage.knowledge-root",()->"target/knowledge-test/"+java.lang.management.ManagementFactory.getRuntimeMXBean().getName().replace('@','-'));
    }
    @AfterAll static void shutdown() throws IOException { MQTT.close();PG.close(); }
    private UUID device() {
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO devices(device_id,serial_number,credential_hash) VALUES (:id,:serial,:hash)",params("id",id,"serial",id.toString(),"hash","0".repeat(64)));
        return id;
    }
    private UUID assign(UUID device,UUID profile,OffsetDateTime start,OffsetDateTime end) {
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO device_assignments(assignment_id,device_id,profile_id,assigned_at,ended_at) VALUES (:id,:device,:profile,:start,:end)",params("id",id,"device",device,"profile",profile,"start",start,"end",end));
        return id;
    }
    private UUID session(UUID assignment,OffsetDateTime start,OffsetDateTime end) {
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO monitoring_sessions(session_id,assignment_id,state,started_at,ended_at) VALUES (:id,:assignment,:state,:start,:end)",params("id",id,"assignment",assignment,"state",end==null?"ACTIVE":"COMPLETED","start",start,"end",end));
        return id;
    }
    private void measurement(UUID id,UUID device,UUID session,OffsetDateTime at,long sequence) {
        db.update("INSERT INTO health_measurements(measurement_id,session_id,device_id,message_id,sequence_no,measured_at,heart_rate,spo2,quality,contact_detected) VALUES (:id,:session,:device,:message,:sequence,:at,75,98,'VALID',TRUE)",
            params("id",id,"session",session,"device",device,"message",id.toString(),"sequence",sequence,"at",at));
    }
    @Test void postgresEnforcesExclusiveActiveAssignmentsOnBothSides() throws Exception {
        var u=user();var p=profile(u);var other=profile(u);var d=device();var second=device();var time=OffsetDateTime.now().minusHours(1);
        assign(d,p,time,null);
        assertThatThrownBy(()->assign(d,other,time,null)).isInstanceOf(DataIntegrityViolationException.class);
        assertThatThrownBy(()->assign(second,p,time,null)).isInstanceOf(DataIntegrityViolationException.class);
    }
    @Test void postgresRejectsMeasurementsFromWrongDeviceOrOutsideAssignment() throws Exception {
        var u=user();var p=profile(u);var d=device();var other=device();var start=OffsetDateTime.now().minusHours(1);
        var s=session(assign(d,p,start,null),start,null);
        assertThatThrownBy(()->measurement(UUID.randomUUID(),other,s,start.plusMinutes(1),1)).isInstanceOf(DataIntegrityViolationException.class);
        assertThatThrownBy(()->measurement(UUID.randomUUID(),d,s,start.minusMinutes(1),2)).isInstanceOf(DataIntegrityViolationException.class);
        measurement(UUID.randomUUID(),d,s,start.plusMinutes(1),1);
        assertThatThrownBy(()->measurement(UUID.randomUUID(),d,s,start.plusMinutes(2),1)).isInstanceOf(DataIntegrityViolationException.class);
    }
    @Test void postgresReassignmentDoesNotMoveHistoricalMeasurements() throws Exception {
        var u=user();var original=profile(u);var next=profile(u);var d=device();var start=OffsetDateTime.now().minusHours(2);var end=start.plusHours(1);
        var s=session(assign(d,original,start,end),start,end);
        UUID measurement=UUID.randomUUID();measurement(measurement,d,s,start.plusMinutes(1),1);
        assign(d,next,end,null);
        var row=db.required("SELECT a.profile_id FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id JOIN device_assignments a ON a.assignment_id=s.assignment_id WHERE m.measurement_id=:id",params("id",measurement));
        assertThat(row.get("profile_id")).isEqualTo(original);
        assertThatThrownBy(()->measurement(UUID.randomUUID(),d,s,end.plusSeconds(1),2)).isInstanceOf(DataIntegrityViolationException.class);
    }
    @Test void postgresDeduplicatesPpgChunksAndActiveSessions() throws Exception {
        var u=user();var p=profile(u);var d=device();var start=OffsetDateTime.now().minusHours(1);var a=assign(d,p,start,null);var s=session(a,start,null);
        assertThatThrownBy(()->session(a,start,null)).isInstanceOf(DataIntegrityViolationException.class);
        UUID recording=UUID.randomUUID();
        db.update("INSERT INTO ppg_recordings(recording_id,session_id,sample_rate_hz,start_time) VALUES (:r,:s,100,:time)",params("r",recording,"s",s,"time",start));
        String sql="INSERT INTO ppg_chunks(chunk_id,recording_id,chunk_sequence,start_sample_offset,sample_count,measured_start_at,storage_state) VALUES (:id,:r,0,0,0,:time,'MISSING')";
        db.update(sql,params("id",UUID.randomUUID(),"r",recording,"time",start));
        assertThatThrownBy(()->db.update(sql,params("id",UUID.randomUUID(),"r",recording,"time",start))).isInstanceOf(DataIntegrityViolationException.class);
    }
    private Map<String,Object> provision(User u) throws Exception {
        var enrollment=devices.provision("SIM-"+UUID.randomUUID());
        call("POST","/api/devices/claim",u.token(),Map.of("token",enrollment.get("enrollment_token")),200);
        return enrollment;
    }
    private UUID assigned(User u,UUID profile,Map<String,Object> device) throws Exception {
        return UUID.fromString(call("POST","/api/devices/"+device.get("device_id")+"/assignments",u.token(),Map.of("profileId",profile),201).get("assignment_id").asText());
    }
    private void online(UUID device) throws Exception {
        // Windows wall-clock reads may repeat. This fixture means a new
        // connection, so order its timestamp at database microsecond precision.
        var at=Times.now(testClock);
        var previous=db.required("SELECT last_status_at FROM devices WHERE device_id=:id",params("id",device)).get("last_status_at");
        if(previous!=null) { var last=OffsetDateTime.parse(previous.toString());if(!at.isAfter(last)) at=last.plusNanos(1000); }
        UUID connectionId=UUID.randomUUID();
        router.accept("devices/"+device+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,device,connectionId,"ONLINE",at,"TEST-SYNTHETIC")),false);
        assertThat(db.required("SELECT connection_id FROM devices WHERE device_id=:id",params("id",device)).get("connection_id")).isEqualTo(connectionId);
    }
    private void ack(UUID device,com.fasterxml.jackson.databind.JsonNode command,boolean accepted) throws Exception {
        router.accept("devices/"+device+"/events",json.writeValueAsBytes(new DeviceProtocol.Ack(1,device,UUID.fromString(command.get("command_id").asText()),UUID.fromString(command.get("assignment_id").asText()),UUID.fromString(command.get("requested_session_id").asText()),accepted,OffsetDateTime.now())),false);
    }
    @Test void claimIsSingleUseAndDoesNotLeakCredentials() throws Exception {
        var owner=user();var other=user();var data=devices.provision("CLAIM-"+UUID.randomUUID());
        var result=call("POST","/api/devices/claim",owner.token(),Map.of("token",data.get("enrollment_token")),200);
        assertThat(result.toString()).doesNotContain("credential","mqtt_password","token_hash");
        call("POST","/api/devices/claim",other.token(),Map.of("token",data.get("enrollment_token")),409);
        assertThat(call("GET","/api/devices",other.token(),null,200)).isEmpty();
        assertThat(db.required("SELECT credential_hash FROM devices WHERE device_id=:id",params("id",data.get("device_id"))).get("credential_hash")).isNotEqualTo(data.get("mqtt_password"));
        var expired=devices.provision("EXPIRED-"+UUID.randomUUID());
        db.update("UPDATE device_enrollment_tokens SET expires_at=:past WHERE device_id=:id",params("past",OffsetDateTime.now().minusSeconds(1),"id",expired.get("device_id")));
        call("POST","/api/devices/claim",owner.token(),Map.of("token",expired.get("enrollment_token")),409);
    }
    @Test void assignmentNeedsBothDeviceCustodyAndProfilePermission() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);var other=profile(owner);var data=provision(owner);UUID device=(UUID)data.get("device_id");
        call("POST","/api/devices/"+device+"/assignments",viewer.token(),Map.of("profileId",p),403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,true),200);
        call("POST","/api/devices/"+device+"/assignments",viewer.token(),Map.of("profileId",p),403);
        assigned(owner,p,data);
        call("POST","/api/devices/"+device+"/assignments",owner.token(),Map.of("profileId",other),409);
        var second=provision(owner);call("POST","/api/devices/"+second.get("device_id")+"/assignments",owner.token(),Map.of("profileId",p),409);
        call("DELETE","/api/devices/"+device+"/assignment",viewer.token(),null,204);
        assigned(owner,other,data);
    }
    @Test void sessionBecomesActiveOnlyAfterAckAndCommandsAreIdempotent() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID device=(UUID)data.get("device_id");UUID assignment=assigned(owner,p,data);
        call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,409);online(device);
        var command=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);
        assertThat(db.count("SELECT COUNT(*) FROM monitoring_sessions WHERE assignment_id=:id",params("id",assignment))).isZero();
        var repeated=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);
        assertThat(repeated.get("command_id")).isEqualTo(command.get("command_id"));
        call("DELETE","/api/devices/"+device+"/assignment",owner.token(),null,409);
        ack(device,command,true);ack(device,command,true);
        assertThat(db.count("SELECT COUNT(*) FROM monitoring_sessions WHERE assignment_id=:id AND state='ACTIVE'",params("id",assignment))).isEqualTo(1);
        call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,409);
        var stop=call("POST","/api/profiles/"+p+"/monitoring/stop",owner.token(),null,202);ack(device,stop,true);
        assertThat(db.required("SELECT state FROM monitoring_sessions WHERE assignment_id=:id",params("id",assignment)).get("state")).isEqualTo("COMPLETED");
        call("DELETE","/api/devices/"+device+"/assignment",owner.token(),null,204);
    }
    @Test void missingAckCannotCreateOrResurrectSession() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        var command=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);
        db.update("UPDATE monitoring_commands SET expires_at=:past WHERE command_id=:id",params("past",OffsetDateTime.now().minusSeconds(1),"id",UUID.fromString(command.get("command_id").asText())));commands.expire();
        ack(d,command,true);
        assertThat(call("GET","/api/monitoring/commands/"+command.get("command_id").asText(),owner.token(),null,200).get("state").asText()).isEqualTo("TIMED_OUT");
        assertThat(db.count("SELECT COUNT(*) FROM monitoring_sessions WHERE assignment_id=:id",params("id",UUID.fromString(command.get("assignment_id").asText())))).isZero();
    }
    @Test void telemetryIsDeduplicatedAndReadPermissionIsCheckedAgain() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");UUID assignment=assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        UUID s=UUID.fromString(start.get("requested_session_id").asText());
        var m=new DeviceProtocol.Measurement(1,d,assignment,s,"test-measurement",0L,OffsetDateTime.now(),74.0,98.0,"VALID",true);byte[] bytes=json.writeValueAsBytes(m);
        router.accept("devices/"+d+"/telemetry/measurements",bytes,false);router.accept("devices/"+d+"/telemetry/measurements",bytes,false);
        assertThat(db.count("SELECT COUNT(*) FROM health_measurements WHERE session_id=:id",params("id",s))).isEqualTo(1);
        var changed=json.readTree(bytes);((com.fasterxml.jackson.databind.node.ObjectNode)changed).put("heart_rate",80);
        assertThatThrownBy(()->router.accept("devices/"+d+"/telemetry/measurements",json.writeValueAsBytes(changed),false)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
        call("GET","/api/profiles/"+p+"/measurements/latest",viewer.token(),null,403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        assertThat(call("GET","/api/profiles/"+p+"/measurements/latest",viewer.token(),null,200).get("data_state").asText()).isEqualTo("CURRENT");
        String history="/api/profiles/"+p+"/measurements?from="+OffsetDateTime.now(java.time.ZoneOffset.UTC).minusHours(1)+"&to="+OffsetDateTime.now(java.time.ZoneOffset.UTC).plusHours(1);
        assertThat(call("GET",history,viewer.token(),null,200).get("items")).hasSize(1);
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);
        call("GET",history,viewer.token(),null,403);
        assertThatThrownBy(()->router.accept("devices/"+UUID.randomUUID()+"/telemetry/measurements",bytes,false)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
        assertThatThrownBy(()->router.accept("devices/"+d+"/telemetry/measurements",bytes,true)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
        var noContact=new DeviceProtocol.Measurement(1,d,assignment,s,"no-contact",1L,OffsetDateTime.now(),null,null,"INVALID",false);
        router.accept("devices/"+d+"/telemetry/measurements",json.writeValueAsBytes(noContact),false);
        var latest=call("GET","/api/profiles/"+p+"/measurements/latest",owner.token(),null,200);assertThat(latest.get("data_state").asText()).isEqualTo("NO_CONTACT");assertThat(latest.get("live_measurement").isNull()).isTrue();
    }
    @Test void offlineHeartbeatInterruptsSessionAndStaleConnectionWillCannotAffectNewOne() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);
        var at=testClock.freeze();UUID old=UUID.randomUUID(),current=UUID.randomUUID();
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"ONLINE",at.minusSeconds(1),"TEST-SYNTHETIC")),false);
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,current,"ONLINE",at,"TEST-SYNTHETIC")),false);
        assertThat(db.required("SELECT connection_id FROM devices WHERE device_id=:id",params("id",d)).get("connection_id")).isEqualTo(current);
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"OFFLINE",null,null)),false);
        assertThat(call("GET","/api/profiles/"+p+"/monitoring",owner.token(),null,200).get("connection_state").asText()).isEqualTo("ONLINE");
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        db.update("UPDATE devices SET last_seen_at=:past WHERE device_id=:id",params("past",at.minusMinutes(1),"id",d));commands.expire();
        var state=call("GET","/api/profiles/"+p+"/monitoring",owner.token(),null,200);assertThat(state.get("connection_state").asText()).isEqualTo("OFFLINE");assertThat(state.get("session").get("state").asText()).isEqualTo("INTERRUPTED");
    }
    @Test void actualTlsMqttSimulatorCompletesStartMeasurementAndStop() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);
        MQTT.credentials.put(d.toString(),data.get("mqtt_password").toString());
        assertThat(connection.connected()).isTrue();
        try(var simulator=new DeviceSimulator(new DeviceSimulator.Config(MQTT.uri(),d,data.get("mqtt_password").toString(),MQTT.certificate.toString()))) {
            simulator.start();
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/profiles/"+p+"/monitoring",owner.token(),null,200).get("connection_state").asText()).isEqualTo("ONLINE"));
            var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);commands.dispatch();
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/monitoring/commands/"+start.get("command_id").asText(),owner.token(),null,200).get("state").asText()).isEqualTo("ACKNOWLEDGED"));
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/profiles/"+p+"/measurements/latest",owner.token(),null,200).get("data_state").asText()).isEqualTo("CURRENT"));
            String raw="/api/profiles/"+p+"/ppg/recordings?sessionId="+start.get("requested_session_id").asText();
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET",raw,owner.token(),null,200)).isNotEmpty());
            var stop=call("POST","/api/profiles/"+p+"/monitoring/stop",owner.token(),null,202);commands.dispatch();
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET","/api/profiles/"+p+"/monitoring",owner.token(),null,200).get("session").get("state").asText()).isEqualTo("COMPLETED"));
            await().atMost(Duration.ofSeconds(10)).untilAsserted(()->assertThat(call("GET",raw,owner.token(),null,200).get(0).get("completeness").asText()).isEqualTo("COMPLETE"));
        }
    }
    @Test void deviceReconnectionInterruptsOldSessionButSameConnectionHeartbeatDoesNot() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);
        // Windows wall-clock reads may repeat. The wire protocol only accepts a
        // strictly newer status, so explicitly order these synthetic heartbeats.
        var at=testClock.freeze();UUID old=UUID.randomUUID(),nextConnection=UUID.randomUUID();
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"ONLINE",at,"ESP32-TEST")),false);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"ONLINE",at.plusSeconds(1),"ESP32-TEST")),false);
        assertThat(db.required("SELECT state FROM monitoring_sessions WHERE session_id=:id",params("id",UUID.fromString(start.get("requested_session_id").asText()))).get("state")).isEqualTo("ACTIVE");
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,nextConnection,"ONLINE",at.plusSeconds(2),"ESP32-TEST")),false);
        assertThat(db.required("SELECT state FROM monitoring_sessions WHERE session_id=:id",params("id",UUID.fromString(start.get("requested_session_id").asText()))).get("state")).isEqualTo("INTERRUPTED");
        var next=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,next,true);
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"ONLINE",at.plusSeconds(1),"ESP32-TEST")),false);
        router.accept("devices/"+d+"/status",json.writeValueAsBytes(new DeviceProtocol.Status(1,d,old,"OFFLINE",null,null)),false);
        assertThat(db.required("SELECT connection_id FROM devices WHERE device_id=:id",params("id",d)).get("connection_id")).isEqualTo(nextConnection);
        assertThat(db.required("SELECT state FROM monitoring_sessions WHERE session_id=:id",params("id",UUID.fromString(next.get("requested_session_id").asText()))).get("state")).isEqualTo("ACTIVE");
    }
    @Test void deviceRebootInvalidatesPendingCommandAndLateAckCannotStartIt() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);online(d);ack(d,start,true);
        var command=call("GET","/api/monitoring/commands/"+start.get("command_id").asText(),owner.token(),null,200);
        assertThat(command.get("state").asText()).isEqualTo("FAILED");assertThat(command.get("failure_reason").asText()).isEqualTo("DEVICE_OFFLINE");
        assertThat(db.count("SELECT COUNT(*) FROM monitoring_sessions WHERE assignment_id=:id",params("id",UUID.fromString(start.get("assignment_id").asText())))).isZero();
    }
    @Test void commandMqttPayloadIncludesStableRequestedTimeForFirmwareClockSkew() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        MQTT.credentials.put(d.toString(),data.get("mqtt_password").toString());
        try(var client=new MqttClient(MQTT.uri(),d+"-firmware-contract",new MemoryPersistence())) {
            var options=new MqttConnectOptions();options.setUserName(d.toString());options.setPassword(data.get("mqtt_password").toString().toCharArray());options.setSocketFactory(MqttConnection.trust(MQTT.certificate.toString()));options.setConnectionTimeout(3);client.setTimeToWait(3000);client.connect(options);
            var received=new java.util.concurrent.LinkedBlockingQueue<MqttMessage>();client.subscribe("devices/"+d+"/commands",1,(topic,message)->received.offer(message));
            var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);commands.dispatch();
            var message=received.poll(5,java.util.concurrent.TimeUnit.SECONDS);assertThat(message).isNotNull();assertThat(message.getQos()).isEqualTo(1);assertThat(message.isRetained()).isFalse();
            var payload=json.readTree(message.getPayload());assertThat(payload.size()).isEqualTo(8);assertThat(payload.get("command_id")).isEqualTo(start.get("command_id"));
            assertThat(OffsetDateTime.parse(payload.get("requested_at").asText()).toInstant()).isEqualTo(OffsetDateTime.parse(start.get("requested_at").asText()).toInstant());
            assertThat(Duration.between(OffsetDateTime.parse(payload.get("requested_at").asText()),OffsetDateTime.parse(payload.get("expires_at").asText())).toSeconds()).isEqualTo(15);
            client.disconnect();
        }
    }
    @Test void nativeFirmwareGeneratedPayloadsAreAcceptedWithExactRawChecksum() throws Exception {
        var fixture=json.readTree(getClass().getResourceAsStream("/firmware-wire.json"));
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id"),a=assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);var at=OffsetDateTime.now();String session=start.get("requested_session_id").asText();
        var ack=(com.fasterxml.jackson.databind.node.ObjectNode)fixture.get("ack");ack.put("device_id",d.toString());ack.put("assignment_id",a.toString());ack.put("session_id",session);ack.put("command_id",start.get("command_id").asText());ack.put("occurred_at",at.toString());
        router.accept("devices/"+d+"/events",json.writeValueAsBytes(ack),false);
        var m=(com.fasterxml.jackson.databind.node.ObjectNode)fixture.get("measurement");m.put("device_id",d.toString());m.put("assignment_id",a.toString());m.put("session_id",session);m.put("measured_at",at.plusNanos(40000000).toString());
        router.accept("devices/"+d+"/telemetry/measurements",json.writeValueAsBytes(m),false);
        var raw=(com.fasterxml.jackson.databind.node.ObjectNode)fixture.get("raw");raw.put("device_id",d.toString());raw.put("session_id",session);raw.put("measured_start_at",at.plusNanos(40000000).toString());
        router.accept("devices/"+d+"/telemetry/ppg-chunks",json.writeValueAsBytes(raw),false);
        var recording=call("GET","/api/profiles/"+p+"/ppg/recordings?sessionId="+session,owner.token(),null,200).get(0);
        assertThat(recording.get("sample_rate_hz").asInt()).isEqualTo(25);assertThat(recording.get("completeness").asText()).isEqualTo("COMPLETE");assertThat(recording.get("total_sample_count").asInt()).isEqualTo(2);
        var samples=call("GET","/api/profiles/"+p+"/ppg/chunks/"+recording.get("chunks").get(0).get("chunk_id").asText()+"/samples",owner.token(),null,200).get("samples");
        assertThat(samples).isEqualTo(raw.get("samples"));
    }
    @Test void mqttRejectsWrongPasswordAndUntrustedServer() throws Exception {
        UUID d=UUID.randomUUID();MQTT.credentials.put(d.toString(),"right-password");
        try(var client=new MqttClient(MQTT.uri(),d+"-attack",new MemoryPersistence())) {
            var options=new MqttConnectOptions();options.setUserName(d.toString());options.setPassword("wrong-password".toCharArray());options.setConnectionTimeout(3);options.setSocketFactory(MqttConnection.trust(MQTT.certificate.toString()));
            assertThatThrownBy(()->client.connect(options)).isInstanceOf(MqttException.class);
            options.setPassword("right-password".toCharArray());options.setSocketFactory(MqttConnection.trust(""));
            assertThatThrownBy(()->client.connect(options)).isInstanceOf(MqttException.class);
        }
    }
    private DeviceProtocol.PpgChunk chunk(UUID d,UUID s,UUID recording,long seq,long offset,OffsetDateTime start,boolean last) {
        var samples=java.util.List.of(new DeviceProtocol.Sample(80100,92000),new DeviceProtocol.Sample(80200,92200));
        return new DeviceProtocol.PpgChunk(1,d,s,recording,seq,100.0,offset,start.plusNanos(offset*10_000_000L),2,samples,PpgCodec.checksum(PpgCodec.encode(samples)),last,last?offset+2:null);
    }
    @Test void pagedRawChunksRespectSessionBoundariesAndRevocation() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);var other=profile(owner);
        var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        UUID s=UUID.fromString(start.get("requested_session_id").asText()),r=UUID.randomUUID();
        String base="/api/profiles/"+p+"/ppg/page?sessionId="+s;
        assertThat(call("GET",base,owner.token(),null,200).get("recording_count").asInt()).isZero();
        var at=OffsetDateTime.now();String topic="devices/"+d+"/telemetry/ppg-chunks";
        for(int i:new int[]{0,2,3,4}) router.accept(topic,json.writeValueAsBytes(chunk(d,s,r,i,2L*i,at,i==4)),false);
        var first=call("GET",base+"&limit=2",owner.token(),null,200);
        assertThat(first.get("chunk_count").asInt()).isEqualTo(5);
        assertThat(first.get("unavailable_chunks").asInt()).isEqualTo(1);
        assertThat(first.get("completeness").asText()).isEqualTo("MISSING_CHUNKS");
        assertThat(first.get("chunks").size()).isEqualTo(2);
        assertThat(first.get("chunks").get(1).get("sample_count").isNull()).isTrue();
        assertThat(first.get("has_previous").asBoolean()).isFalse();
        assertThat(first.get("has_next").asBoolean()).isTrue();
        assertThat(first.toString()).doesNotContain("storage_ref","payload_hash");
        String page=base+"&recordingId="+r+"&limit=2";
        var second=call("GET",page+"&afterSequence=1",owner.token(),null,200);
        assertThat(second.get("chunks").get(0).get("chunk_sequence").asInt()).isEqualTo(2);
        assertThat(second.get("completeness").asText()).isEqualTo("MISSING_CHUNKS");
        var end=call("GET",page+"&afterSequence=3",owner.token(),null,200);
        assertThat(end.get("chunks").size()).isOne();
        assertThat(end.get("has_previous").asBoolean()).isTrue();
        assertThat(end.get("has_next").asBoolean()).isFalse();
        assertThat(call("GET",page+"&beforeSequence=4",owner.token(),null,200).get("chunks")).isEqualTo(second.get("chunks"));
        router.accept(topic,json.writeValueAsBytes(chunk(d,s,r,1,2,at,false)),false);
        assertThat(call("GET",page,owner.token(),null,200).get("completeness").asText()).isEqualTo("COMPLETE");
        for(String bad:new String[]{"limit=0","limit=101","beforeSequence=-1","afterSequence=0",
                "recordingId="+r+"&afterSequence=1&beforeSequence=4","recordingId="+r+"&afterSequence=4"})
            call("GET",base+"&"+bad,owner.token(),null,400);
        call("GET",page.replace(p.toString(),other.toString()),owner.token(),null,404);
        call("GET",page.replace(s.toString(),UUID.randomUUID().toString()),owner.token(),null,404);
        call("GET",page,viewer.token(),null,403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        call("GET",page,viewer.token(),null,200);
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);
        call("GET",page+"&afterSequence=1",viewer.token(),null,403);
    }

    @Test void longRawSessionIsBoundedAndCanReachRecording101() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");
        assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        UUID s=UUID.fromString(start.get("requested_session_id").asText()),r=UUID.randomUUID();
        var args=params("s",s,"r",r);
        db.update("INSERT INTO ppg_recordings(recording_id,session_id,sample_rate_hz,start_time) VALUES (:r,:s,100,now())",args);
        db.update("INSERT INTO ppg_chunks(chunk_id,recording_id,chunk_sequence,sample_count,storage_state) SELECT gen_random_uuid(),:r,i,0,'MISSING' FROM generate_series(0,500) AS i",args);
        String root="/api/profiles/"+p+"/ppg/";
        call("GET",root+"recordings?sessionId="+s,owner.token(),null,409);
        String page=root+"page?sessionId="+s;
        var first=call("GET",page,owner.token(),null,200);
        assertThat(first.get("chunks").size()).isEqualTo(25);
        assertThat(first.get("chunk_count").asInt()).isEqualTo(501);
        var last=call("GET",page+"&recordingId="+r+"&afterSequence=499",owner.token(),null,200);
        assertThat(last.get("chunks").get(0).get("chunk_sequence").asInt()).isEqualTo(500);
        db.update("INSERT INTO ppg_recordings(recording_id,session_id,sample_rate_hz,start_time) SELECT gen_random_uuid(),:s,100,now()+interval '1 second' FROM generate_series(1,100)",args);
        var id=db.required("SELECT recording_id FROM ppg_recordings WHERE session_id=:s ORDER BY start_time DESC,recording_id DESC LIMIT 1",args).get("recording_id");
        var finalPage=call("GET",page+"&recordingId="+id,owner.token(),null,200);
        assertThat(finalPage.get("recording_number").asInt()).isEqualTo(101);
        assertThat(finalPage.get("next_recording_id").isNull()).isTrue();
        var back=call("GET",page+"&recordingId="+finalPage.get("previous_recording_id").asText(),owner.token(),null,200);
        assertThat(back.get("next_recording_id").asText()).isEqualTo(id.toString());
    }
    @Test void rawChunksHaveChecksumsExplicitGapsAndNoDuplicateFiles() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);
        UUID s=UUID.fromString(start.get("requested_session_id").asText()),r=UUID.randomUUID();var at=OffsetDateTime.now();String topic="devices/"+d+"/telemetry/ppg-chunks";
        byte[] first=json.writeValueAsBytes(chunk(d,s,r,0,0,at,false));router.accept(topic,first,false);router.accept(topic,first,false);
        assertThat(db.count("SELECT COUNT(*) FROM ppg_chunks WHERE recording_id=:id",params("id",r))).isEqualTo(1);
        router.accept(topic,json.writeValueAsBytes(chunk(d,s,r,2,4,at,true)),false);
        String uri="/api/profiles/"+p+"/ppg/recordings?sessionId="+s;
        var incomplete=call("GET",uri,owner.token(),null,200).get(0);assertThat(incomplete.get("completeness").asText()).isEqualTo("MISSING_CHUNKS");assertThat(incomplete.get("chunks").get(1).get("sample_count").isNull()).isTrue();
        router.accept(topic,json.writeValueAsBytes(chunk(d,s,r,1,2,at,false)),false);
        var complete=call("GET",uri,owner.token(),null,200).get(0);assertThat(complete.get("completeness").asText()).isEqualTo("COMPLETE");assertThat(complete.get("total_sample_count").asLong()).isEqualTo(6);
        var corrupt=(com.fasterxml.jackson.databind.node.ObjectNode)json.readTree(first);corrupt.put("checksum","0".repeat(64));
        assertThatThrownBy(()->router.accept(topic,json.writeValueAsBytes(corrupt),false)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
        String samples="/api/profiles/"+p+"/ppg/chunks/"+complete.get("chunks").get(0).get("chunk_id").asText()+"/samples";
        call("GET",samples,viewer.token(),null,403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        assertThat(call("GET",samples,viewer.token(),null,200).get("samples").get(0).get("red").asInt()).isEqualTo(80100);
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);call("GET",samples,viewer.token(),null,403);
        assertThat(complete.toString()).doesNotContain("storage_ref","payload_hash");
    }
    @Test void brokerAclPreventsDeviceFromPublishingAnotherDevicesStatus() throws Exception {
        var owner=user();var own=provision(owner);var victim=provision(owner);UUID a=(UUID)own.get("device_id"),b=(UUID)victim.get("device_id");
        MQTT.credentials.put(a.toString(),own.get("mqtt_password").toString());
        try(var client=new MqttClient(MQTT.uri(),a+"-spoof",new MemoryPersistence())) {
            var options=new MqttConnectOptions();options.setUserName(a.toString());options.setPassword(own.get("mqtt_password").toString().toCharArray());options.setSocketFactory(MqttConnection.trust(MQTT.certificate.toString()));options.setConnectionTimeout(3);client.setTimeToWait(3000);client.connect(options);
            var bytes=json.writeValueAsBytes(new DeviceProtocol.Status(1,b,UUID.randomUUID(),"ONLINE",OffsetDateTime.now(),"SPOOF"));
            try { client.publish("devices/"+b+"/status",bytes,1,false); } catch(MqttException expected) { /* MQTT 3.1.1 denial may close the connection. */ }
            await().during(Duration.ofMillis(300)).atMost(Duration.ofSeconds(3)).untilAsserted(()->assertThat(db.required("SELECT connection_state FROM devices WHERE device_id=:id",params("id",b)).get("connection_state")).isEqualTo("OFFLINE"));
            if(client.isConnected()) client.disconnect();
        }
    }
    @Test void provisioningExportRollsBackAndNeverOverwritesAnExistingFile() throws Exception {
        var directory=java.nio.file.Path.of(".runtime","provision-test").toAbsolutePath();java.nio.file.Files.createDirectories(directory);
        String serial="EXPORT-"+UUID.randomUUID();var file=directory.resolve(UUID.randomUUID()+".json");var duplicate=directory.resolve(UUID.randomUUID()+".json");
        try {
            exports.write(serial,file,MQTT.uri(),MQTT.certificate.toString());var artifact=json.readTree(java.nio.file.Files.readAllBytes(file));
            var row=db.required("SELECT credential_hash FROM devices WHERE device_id=:id",params("id",UUID.fromString(artifact.get("device_id").asText())));
            assertThat(row.get("credential_hash")).isEqualTo(vn.familyhealth.auth.Tokens.hash(artifact.get("mqtt_password").asText()));
            assertThatThrownBy(()->exports.write(serial,duplicate,MQTT.uri(),MQTT.certificate.toString())).isInstanceOf(DataIntegrityViolationException.class);
            assertThat(java.nio.file.Files.exists(duplicate)).isFalse();
            String originalHash=PpgCodec.checksum(java.nio.file.Files.readAllBytes(file));
            assertThatThrownBy(()->exports.write("OTHER-"+UUID.randomUUID(),file,MQTT.uri(),MQTT.certificate.toString())).isInstanceOf(java.nio.file.FileAlreadyExistsException.class);
            assertThat(PpgCodec.checksum(java.nio.file.Files.readAllBytes(file))).isEqualTo(originalHash);
        } finally { java.nio.file.Files.deleteIfExists(file);java.nio.file.Files.deleteIfExists(duplicate); }
    }
    @Test void operatorProvisioningCommandExitsAndCreatesPrivateArtifact() throws Exception {
        var output=java.nio.file.Path.of(".runtime","provision-test",UUID.randomUUID()+".json").toAbsolutePath();
        var log=java.nio.file.Path.of("target","provision-command.log").toAbsolutePath();String serial="CLI-"+UUID.randomUUID();
        String executable=System.getProperty("os.name").startsWith("Windows")?"java.exe":"java";
        var processBuilder=new ProcessBuilder(java.nio.file.Path.of(System.getProperty("java.home"),"bin",executable).toString(),"-cp",System.getProperty("java.class.path"),"vn.familyhealth.Application",
            "--server.port=0","--app.mqtt.enabled=false","--app.monitoring.jobs-enabled=false","--app.notifications.jobs-enabled=false","--app.provision.serial="+serial,"--app.provision.output="+output,
            "--spring.flyway.locations=classpath:db/migration/identity,classpath:db/migration/monitoring,classpath:db/migration/alerts,classpath:db/migration/knowledge,classpath:db/migration/postgresql");
        processBuilder.environment().put("DATABASE_URL",PG.getJdbcUrl("postgres","postgres"));processBuilder.environment().put("DATABASE_USER","postgres");processBuilder.environment().put("DATABASE_PASSWORD","");
        var process=processBuilder.redirectErrorStream(true).redirectOutput(log.toFile()).start();
        try {
            boolean finished=process.waitFor(60,java.util.concurrent.TimeUnit.SECONDS);if(!finished) process.destroyForcibly();
            assertThat(finished).as("Provisioning command should exit; diagnostics in target/provision-command.log").isTrue();
            assertThat(process.exitValue()).as("Provisioning command exit status; diagnostics in target/provision-command.log").isZero();
            assertThat(java.nio.file.Files.exists(output)).isTrue();
            assertThat(db.count("SELECT COUNT(*) FROM devices WHERE serial_number=:serial",params("serial",serial))).isEqualTo(1);
        } finally { if(process.isAlive()) process.destroyForcibly();java.nio.file.Files.deleteIfExists(output); }
    }
    @Test void closingSessionKeepsClockSkewedMeasurementsAndRawInsideItsInterval() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");UUID assignment=assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);ack(d,start,true);UUID session=UUID.fromString(start.get("requested_session_id").asText());
        var measured=OffsetDateTime.now(java.time.ZoneOffset.UTC).plusSeconds(3);
        router.accept("devices/"+d+"/telemetry/measurements",json.writeValueAsBytes(new DeviceProtocol.Measurement(1,d,assignment,session,"clock-skew",0L,measured,75.0,98.0,"VALID",true)),false);
        var raw=chunk(d,session,UUID.randomUUID(),0,0,measured.plusNanos(100_000_000),true);
        router.accept("devices/"+d+"/telemetry/ppg-chunks",json.writeValueAsBytes(raw),false);
        var stop=call("POST","/api/profiles/"+p+"/monitoring/stop",owner.token(),null,202);ack(d,stop,true);
        assertThat(db.count("SELECT COUNT(*) FROM health_measurements m JOIN monitoring_sessions s ON s.session_id=m.session_id WHERE s.session_id=:id AND m.measured_at>s.ended_at",params("id",session))).isZero();
        assertThat(db.count("SELECT COUNT(*) FROM ppg_chunks c JOIN ppg_recordings r ON r.recording_id=c.recording_id JOIN monitoring_sessions s ON s.session_id=r.session_id WHERE s.session_id=:id AND c.measured_start_at+((c.sample_count-1)/r.sample_rate_hz)*INTERVAL '1 second'>s.ended_at",params("id",session))).isZero();
        call("DELETE","/api/devices/"+d+"/assignment",owner.token(),null,409);
        await().atMost(Duration.ofSeconds(6)).untilAsserted(()->call("DELETE","/api/devices/"+d+"/assignment",owner.token(),null,204));
    }
    @Test void rawAtAckTimeWithSubMicrosecondPrecisionIsNotRejectedByPostgresRounding() throws Exception {
        var owner=user();var p=profile(owner);var data=provision(owner);UUID d=(UUID)data.get("device_id");assigned(owner,p,data);online(d);
        var start=call("POST","/api/profiles/"+p+"/monitoring/start",owner.token(),null,202);UUID session=UUID.fromString(start.get("requested_session_id").asText());
        // PostgreSQL would round .999999900 into the following microsecond if we stored it directly.
        var at=OffsetDateTime.now(java.time.ZoneOffset.UTC).withNano(999_999_900);
        router.accept("devices/"+d+"/events",json.writeValueAsBytes(new DeviceProtocol.Ack(1,d,UUID.fromString(start.get("command_id").asText()),UUID.fromString(start.get("assignment_id").asText()),session,true,at)),false);
        UUID recording=UUID.randomUUID();router.accept("devices/"+d+"/telemetry/ppg-chunks",json.writeValueAsBytes(chunk(d,session,recording,0,0,at,true)),false);
        assertThat(db.count("SELECT COUNT(*) FROM ppg_recordings WHERE recording_id=:id",params("id",recording))).isEqualTo(1);
    }
    record Monitoring(User owner,UUID profile,UUID device,UUID assignment,UUID session) {}
    private Monitoring monitoring() throws Exception {
        var u=user();UUID p=profile(u);var provisioned=provision(u);UUID d=(UUID)provisioned.get("device_id"),a=assigned(u,p,provisioned);online(d);
        var command=call("POST","/api/profiles/"+p+"/monitoring/start",u.token(),null,202);ack(d,command,true);
        testClock.freeze();return new Monitoring(u,p,d,a,UUID.fromString(command.get("requested_session_id").asText()));
    }
    private String rulePath(Monitoring m) { return "/api/profiles/"+m.profile()+"/alert-rules"; }
    private com.fasterxml.jackson.databind.JsonNode rule(Monitoring m,int seconds) throws Exception {
        return call("POST",rulePath(m),m.owner().token(),Map.of("metric","HEART_RATE","minValue",60,"maxValue",100,"durationSeconds",seconds,"enabled",true),201);
    }
    private byte[] feed(Monitoring m,long seq,Double hr,Double spo2,String quality,boolean contact,OffsetDateTime at) throws Exception {
        byte[] bytes=json.writeValueAsBytes(new DeviceProtocol.Measurement(1,m.device(),m.assignment(),m.session(),m.session()+"-"+seq,seq,at,hr,spo2,quality,contact));
        router.accept("devices/"+m.device()+"/telemetry/measurements",bytes,false);return bytes;
    }
    private byte[] valid(Monitoring m,long seq,double hr) throws Exception { return feed(m,seq,hr,98.0,"VALID",true,Times.now(testClock)); }
    private long active(Monitoring m,String type) { return db.count("SELECT COUNT(*) FROM alert_events WHERE profile_id=:id AND event_type=:type AND lifecycle_state='ACTIVE'",params("id",m.profile(),"type",type)); }
    private java.util.List<UUID> deliveryIds(Monitoring m,User user) { return db.rows("SELECT d.delivery_id FROM push_deliveries d JOIN notifications n ON n.notification_id=d.notification_id JOIN alert_events e ON e.alert_id=n.alert_id WHERE e.profile_id=:profile AND n.recipient_user_id=:user",params("profile",m.profile(),"user",user.id())).stream().map(r->vn.familyhealth.shared.Db.uuid(r,"delivery_id")).toList(); }
    private void endpoint(User u,String token) throws Exception { call("POST","/api/push-endpoints",u.token(),Map.of("platform","ANDROID","token",token),201); }
    private String statPath(UUID profile,OffsetDateTime from,OffsetDateTime to) { return "/api/profiles/"+profile+"/statistics?from="+from+"&to="+to; }
    @Test void alertRulePermissionsValidationAndOptimisticVersionAreEnforced() throws Exception {
        var m=monitoring();var viewer=user();
        call("POST",rulePath(m),viewer.token(),Map.of("metric","SPO2","minValue",90,"durationSeconds",3,"enabled",true),403);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(viewer,false,false,true,false,false),200);
        var r=call("POST",rulePath(m),viewer.token(),Map.of("metric","SPO2","minValue",90,"durationSeconds",3,"enabled",true),201);
        assertThat(call("GET",rulePath(m),viewer.token(),null,200)).hasSize(1);
        call("POST",rulePath(m),viewer.token(),Map.of("metric","SPO2","minValue",101,"durationSeconds",3,"enabled",true),400);
        call("POST",rulePath(m),viewer.token(),Map.of("metric","HEART_RATE","minValue",100,"maxValue",60,"durationSeconds",3,"enabled",true),400);
        call("POST",rulePath(m),viewer.token(),Map.of("metric","HEART_RATE","durationSeconds",3,"enabled",true),400);
        var updated=call("PUT",rulePath(m)+"/"+r.get("rule_id").asText(),viewer.token(),Map.of("metric","SPO2","minValue",89,"durationSeconds",4,"enabled",true,"version",1),200);
        assertThat(updated.get("version").asInt()).isEqualTo(2);
        call("PUT",rulePath(m)+"/"+r.get("rule_id").asText(),viewer.token(),Map.of("metric","SPO2","minValue",88,"durationSeconds",4,"enabled",true,"version",1),409);
        call("DELETE","/api/profiles/"+m.profile()+"/grants/"+viewer.id(),m.owner().token(),null,204);call("GET",rulePath(m),viewer.token(),null,403);
    }
    @Test void alertNeedsSustainedValidDataAndDuplicateMessagesDoNotDuplicateRecipients() throws Exception {
        var m=monitoring();var receiver=user();var viewOnly=user();var familyMember=user();UUID family=family(m.owner());join(m.owner(),family,familyMember);
        call("POST","/api/profiles/"+m.profile()+"/families",m.owner().token(),Map.of("familyId",family),204);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(receiver,true,true,false,false,false),200);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(viewOnly,true,false,false,false,false),200);
        rule(m,10);valid(m,0,120);testClock.advance(4);valid(m,1,121);testClock.advance(4);valid(m,2,122);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        testClock.advance(2);byte[] last=valid(m,3,123);router.accept("devices/"+m.device()+"/telemetry/measurements",last,false);
        assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        assertThat(db.count("SELECT COUNT(*) FROM notifications n JOIN alert_events e ON e.alert_id=n.alert_id WHERE e.profile_id=:id",params("id",m.profile()))).isEqualTo(2);
        assertThat(call("GET","/api/notifications",viewOnly.token(),null,200).get("items")).isEmpty();assertThat(call("GET","/api/notifications",familyMember.token(),null,200).get("items")).isEmpty();
        testClock.advance(1);valid(m,4,124);assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        testClock.advance(1);valid(m,5,80);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        assertThat(db.required("SELECT clear_reason FROM alert_events WHERE profile_id=:id",params("id",m.profile())).get("clear_reason")).isEqualTo("RETURNED_TO_RANGE");
    }
    @Test void gapsAndInvalidDataResetDurationInsteadOfImplyingContinuousBreach() throws Exception {
        var m=monitoring();rule(m,5);valid(m,0,120);testClock.advance(6);valid(m,1,120);testClock.advance(4);valid(m,2,120);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        testClock.advance(1);valid(m,3,120);assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        testClock.advance(1);feed(m,4,null,null,"INVALID",true,Times.now(testClock));assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        assertThat(db.required("SELECT clear_reason FROM alert_events WHERE profile_id=:id",params("id",m.profile())).get("clear_reason")).isEqualTo("DATA_UNAVAILABLE");
        testClock.advance(1);valid(m,5,120);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
    }
    @Test void changingBreachDirectionStartsANewDurationWindow() throws Exception {
        var m=monitoring();rule(m,5);valid(m,0,50);testClock.advance(4);valid(m,1,120);testClock.advance(2);valid(m,2,120);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        testClock.advance(3);valid(m,3,120);assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        var response=call("GET","/api/profiles/"+m.profile()+"/alerts",m.owner().token(),null,200);
        assertThat(response.get("items").get(0).get("rule_snapshot").get("breach_side").asText()).isEqualTo("HIGH");
    }
    @Test void staleAndOutOfOrderDataCannotReopenAnAlert() throws Exception {
        var m=monitoring();rule(m,0);var first=Times.now(testClock);valid(m,0,120);testClock.advance(2);valid(m,1,80);
        feed(m,2,130.0,98.0,"VALID",true,first.plusSeconds(1));assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        testClock.advance(1);valid(m,3,120);assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        testClock.advance(16);alertEngine.expire();assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        feed(m,4,140.0,98.0,"VALID",true,first.plusSeconds(3));assertThat(active(m,"PHYSIOLOGICAL")).isZero();
        assertThat(db.count("SELECT COUNT(*) FROM alert_events WHERE profile_id=:id AND clear_reason='STALE_DATA'",params("id",m.profile()))).isEqualTo(1);
    }
    @Test void noContactAndOfflineAreOperationalEventsWithNoPhysiologicalInference() throws Exception {
        var m=monitoring();rule(m,0);valid(m,0,120);testClock.advance(1);feed(m,1,null,null,"INVALID",false,Times.now(testClock));
        assertThat(active(m,"PHYSIOLOGICAL")).isZero();assertThat(active(m,"NO_CONTACT")).isEqualTo(1);
        testClock.advance(1);valid(m,2,80);assertThat(active(m,"NO_CONTACT")).isZero();
        UUID connectionId=(UUID)db.required("SELECT connection_id FROM devices WHERE device_id=:id",params("id",m.device())).get("connection_id");
        byte[] offline=json.writeValueAsBytes(new DeviceProtocol.Status(1,m.device(),connectionId,"OFFLINE",null,null));
        router.accept("devices/"+m.device()+"/status",offline,false);router.accept("devices/"+m.device()+"/status",offline,false);
        assertThat(active(m,"OFFLINE")).isEqualTo(1);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
    }
    @Test void ruleEditsPreserveTheOriginalEventSnapshotAndApplyOnlyToNewObservations() throws Exception {
        var m=monitoring();var rule=rule(m,0);valid(m,0,120);
        var event=call("GET","/api/profiles/"+m.profile()+"/alerts",m.owner().token(),null,200).get("items").get(0);
        testClock.advance(1);call("PUT",rulePath(m)+"/"+rule.get("rule_id").asText(),m.owner().token(),Map.of("metric","HEART_RATE","minValue",60,"maxValue",150,"durationSeconds",0,"enabled",true,"version",1),200);
        var old=call("GET","/api/profiles/"+m.profile()+"/alerts/"+event.get("alert_id").asText(),m.owner().token(),null,200);
        assertThat(old.get("rule_snapshot").get("max_value").asDouble()).isEqualTo(100);assertThat(old.get("clear_reason").asText()).isEqualTo("RULE_CHANGED");
        valid(m,1,120);assertThat(active(m,"PHYSIOLOGICAL")).isZero();
    }
    @Test void notificationAcknowledgementIsPrivateAndDoesNotClearTheEvent() throws Exception {
        var m=monitoring();var receiver=user();call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(receiver,false,true,false,false,false),200);rule(m,0);valid(m,0,120);
        var n=call("GET","/api/notifications",receiver.token(),null,200).get("items").get(0);String path="/api/notifications/"+n.get("notification_id").asText();
        assertThat(n.toString()).doesNotContain("rule_snapshot","heart_rate","trigger_value");call("GET","/api/profiles/"+m.profile()+"/alerts",receiver.token(),null,403);
        var ack=call("POST",path+"/acknowledge",receiver.token(),null,200);assertThat(ack.get("read_at").isNull()).isFalse();assertThat(ack.get("acknowledged_at").isNull()).isFalse();
        assertThat(call("POST",path+"/acknowledge",receiver.token(),null,200).get("acknowledged_at")).isEqualTo(ack.get("acknowledged_at"));assertThat(active(m,"PHYSIOLOGICAL")).isEqualTo(1);
        String ownerId=db.required("SELECT notification_id FROM notifications WHERE alert_id=:alert AND recipient_user_id=:user",params("alert",UUID.fromString(n.get("alert_id").asText()),"user",m.owner().id())).get("notification_id").toString();call("POST","/api/notifications/"+ownerId+"/read",receiver.token(),null,404);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(receiver,true,false,false,false,false),200);assertThat(call("GET","/api/notifications",receiver.token(),null,200).get("items")).isEmpty();call("GET",path,receiver.token(),null,403);
    }
    @Test void revokedGrantPreventsQueuedPushDelivery() throws Exception {
        var m=monitoring();var receiver=user();call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(receiver,false,true,false,false,false),200);endpoint(receiver,"test-fcm-"+UUID.randomUUID());rule(m,0);valid(m,0,120);
        var ids=deliveryIds(m,receiver);assertThat(ids).hasSize(1);call("DELETE","/api/profiles/"+m.profile()+"/grants/"+receiver.id(),m.owner().token(),null,204);deliveries.deliver(ids.getFirst());
        assertThat(push.calls).isEmpty();assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",ids.getFirst())).get("state")).isEqualTo("CANCELLED");
    }
    @Test void pushDeliveryChecksLogoutAndEndpointTransfer() throws Exception {
        var m=monitoring();var receiver=user();var other=user();call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(receiver,false,true,false,false,false),200);String token="test-fcm-"+UUID.randomUUID();endpoint(receiver,token);rule(m,0);valid(m,0,120);
        var id=deliveryIds(m,receiver).getFirst();endpoint(other,token);assertThat(call("GET","/api/push-endpoints",receiver.token(),null,200)).isEmpty();deliveries.deliver(id);assertThat(push.calls).isEmpty();
        testClock.advance(1);valid(m,1,80);endpoint(receiver,token);testClock.advance(1);valid(m,2,120);var next=deliveryIds(m,receiver).stream().filter(x->!x.equals(id)).findFirst().orElseThrow();
        call("POST","/api/auth/logout",receiver.token(),null,204);deliveries.deliver(next);assertThat(push.calls).isEmpty();
        assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",next)).get("state")).isEqualTo("CANCELLED");
    }
    @Test void pushRetriesAreBoundedAndKeepInAppReadStateIndependent() throws Exception {
        var m=monitoring();endpoint(m.owner(),"retry-fcm-"+UUID.randomUUID());rule(m,0);valid(m,0,120);UUID id=deliveryIds(m,m.owner()).getFirst();push.next=PushGateway.Outcome.RETRY;
        deliveries.deliver(id);deliveries.deliver(id);assertThat(push.calls).hasSize(1);
        for(int i=0;i<4;i++) { testClock.advance(60);deliveries.deliver(id); }
        assertThat(push.calls).hasSize(5);assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",id)).get("state")).isEqualTo("FAILED");
        var notification=call("GET","/api/notifications",m.owner().token(),null,200).get("items").get(0);assertThat(notification.get("read_at").isNull()).isTrue();assertThat(notification.get("delivery_state").asText()).isEqualTo("FAILED");
    }
    @Test void successfulPushContainsOnlyIdentifiersAndIsNotSentTwice() throws Exception {
        var m=monitoring();endpoint(m.owner(),"success-fcm-"+UUID.randomUUID());rule(m,0);valid(m,0,120);UUID id=deliveryIds(m,m.owner()).getFirst();deliveries.deliver(id);deliveries.deliver(id);
        assertThat(push.calls).hasSize(1);assertThat(push.calls.getFirst()).containsOnlyKeys("notification_id","alert_id");assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",id)).get("state")).isEqualTo("SENT");
    }
    @Test void windowsEndpointValidationPreventsServerSideRequestForgery() throws Exception {
        var u=user();
        for(String uri:java.util.List.of("http://localhost/private/long-enough","https://169.254.169.254/latest/meta-data","https://wns.notify.windows.com.evil.example/channel","https://attacker@wns.notify.windows.com/channel","https://wns.notify.windows.com:8443/channel")) call("POST","/api/push-endpoints",u.token(),Map.of("platform","WINDOWS","token",uri),400);
        var endpoint=call("POST","/api/push-endpoints",u.token(),Map.of("platform","WINDOWS","token","https://test.notify.windows.com/channel?token=synthetic"),201);assertThat(endpoint.toString()).doesNotContain("token=","endpoint_or_token","endpoint_hash");
    }
    @Test void statisticsUseOnlyValidSamplesAndDoNotReplaceMissingDataWithZero() throws Exception {
        var m=monitoring();var start=Times.now(testClock).minusSeconds(1);valid(m,0,70);testClock.advance(1);feed(m,1,90.0,100.0,"VALID",true,Times.now(testClock));testClock.advance(1);feed(m,2,200.0,20.0,"UNCERTAIN",true,Times.now(testClock));testClock.advance(1);feed(m,3,null,null,"INVALID",false,Times.now(testClock));
        String path=statPath(m.profile(),start,Times.now(testClock).plusSeconds(1));var stats=call("GET",path,m.owner().token(),null,200);
        assertThat(stats.get("observed_count").asLong()).isEqualTo(4);assertThat(stats.get("valid_count").asLong()).isEqualTo(2);assertThat(stats.get("excluded_count").asLong()).isEqualTo(2);assertThat(stats.get("heart_rate_avg").asDouble()).isEqualTo(80);assertThat(stats.get("spo2_avg").asDouble()).isEqualTo(99);
        var buckets=call("GET",path.replace("/statistics?","/statistics/buckets?")+"&bucket=MINUTE",m.owner().token(),null,200);long count=0;for(var bucket:buckets.get("items")) count+=bucket.get("valid_count").asLong();assertThat(count).isEqualTo(2);
        var empty=call("GET",statPath(m.profile(),start.minusHours(1),start.minusMinutes(1)),m.owner().token(),null,200);assertThat(empty.get("data_state").asText()).isEqualTo("NO_DATA");assertThat(empty.get("heart_rate_avg").isNull()).isTrue();
    }
    @Test void statisticsRespectRevocationAndHistoricalOwnershipAfterReassignment() throws Exception {
        var m=monitoring();var viewer=user();rule(m,0);valid(m,0,80);var from=Times.now(testClock).minusMinutes(1);var to=Times.now(testClock).plusMinutes(1);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(viewer,true,false,false,false,false),200);String path=statPath(m.profile(),from,to);assertThat(call("GET",path,viewer.token(),null,200).get("valid_count").asLong()).isEqualTo(1);
        call("DELETE","/api/profiles/"+m.profile()+"/grants/"+viewer.id(),m.owner().token(),null,204);call("GET",path,viewer.token(),null,403);
        testClock.reset();var stop=call("POST","/api/profiles/"+m.profile()+"/monitoring/stop",m.owner().token(),null,202);ack(m.device(),stop,true);call("DELETE","/api/devices/"+m.device()+"/assignment",m.owner().token(),null,204);
        UUID next=profile(m.owner());call("POST","/api/devices/"+m.device()+"/assignments",m.owner().token(),Map.of("profileId",next),201);
        assertThat(call("GET",path,m.owner().token(),null,200).get("valid_count").asLong()).isEqualTo(1);assertThat(call("GET",statPath(next,from,to),m.owner().token(),null,200).get("observed_count").asLong()).isZero();
    }
    @Test void unconfiguredProviderAndExpiredEndpointsAreNeverReportedAsSent() throws Exception {
        var m=monitoring();endpoint(m.owner(),"expired-fcm-"+UUID.randomUUID());rule(m,0);valid(m,0,120);var first=deliveryIds(m,m.owner()).getFirst();
        push.next=PushGateway.Outcome.UNCONFIGURED;deliveries.deliver(first);assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",first)).get("state")).isEqualTo("UNCONFIGURED");
        testClock.advance(1);valid(m,1,80);testClock.advance(1);valid(m,2,120);var second=deliveryIds(m,m.owner()).stream().filter(id->!id.equals(first)).findFirst().orElseThrow();
        push.next=PushGateway.Outcome.UNREGISTERED;deliveries.deliver(second);assertThat(db.required("SELECT state FROM push_deliveries WHERE delivery_id=:id",params("id",second)).get("state")).isEqualTo("FAILED");
        assertThat(call("GET","/api/push-endpoints",m.owner().token(),null,200).get(0).get("active").asBoolean()).isFalse();
    }
    @Test void statisticsExplicitlyDistinguishAnInvalidOnlyInterval() throws Exception {
        var m=monitoring();var from=Times.now(testClock).minusSeconds(1);feed(m,0,null,null,"INVALID",false,Times.now(testClock));
        var stats=call("GET",statPath(m.profile(),from,Times.now(testClock).plusSeconds(1)),m.owner().token(),null,200);
        assertThat(stats.get("data_state").asText()).isEqualTo("NO_VALID_DATA");assertThat(stats.get("valid_count").asLong()).isZero();assertThat(stats.get("heart_rate_avg").isNull()).isTrue();assertThat(stats.get("spo2_min").isNull()).isTrue();
    }
    @Test void deviceManagementPermissionDoesNotExposeHealthMeasurements() throws Exception {
        var m=monitoring();var manager=user();call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(manager,false,false,false,false,true),200);
        var metadata=call("GET","/api/profiles/"+m.profile()+"/device-management",manager.token(),null,200);
        assertThat(metadata.get("assigned").asBoolean()).isTrue();assertThat(metadata.toString()).doesNotContain("heart_rate","spo2","measurement","credential_hash");
        call("GET","/api/profiles/"+m.profile()+"/measurements/latest",manager.token(),null,403);
        call("DELETE","/api/profiles/"+m.profile()+"/grants/"+manager.id(),m.owner().token(),null,204);call("GET","/api/profiles/"+m.profile()+"/device-management",manager.token(),null,403);
    }
    @Test void aiToolsComputeStatisticsAndComparisonOnlyOnAuthorizedValidSamples() throws Exception {
        var m=monitoring();var start=Times.now(testClock).minusSeconds(1);valid(m,0,80);testClock.advance(2);valid(m,1,100);testClock.advance(2);feed(m,2,null,null,"INVALID",false,Times.now(testClock));
        var end=Times.now(testClock).plusSeconds(1);
        var stats=call("POST","/api/ai/tools/getHealthStatistics",m.owner().token(),Map.of("profileId",m.profile(),"from",start,"to",end),200).get("data");
        assertThat(stats.get("valid_count").asLong()).isEqualTo(2);assertThat(stats.get("heart_rate_avg").asDouble()).isEqualTo(90);assertThat(stats.get("excluded_count").asLong()).isEqualTo(1);
        var comparison=call("POST","/api/ai/tools/compareHealthPeriods",m.owner().token(),Map.of("profileId",m.profile(),"from",start,"to",start.plusSeconds(2),"periodBFrom",start.plusSeconds(2),"periodBTo",end),200).get("data");
        assertThat(comparison.get("comparable").asBoolean()).isTrue();assertThat(comparison.get("delta_b_minus_a").get("heart_rate_avg").asDouble()).isEqualTo(20);
        var absent=call("POST","/api/ai/tools/compareHealthPeriods",m.owner().token(),Map.of("profileId",m.profile(),"from",start,"to",end,"periodBFrom",end,"periodBTo",end.plusMinutes(1)),200).get("data");
        assertThat(absent.get("comparable").asBoolean()).isFalse();assertThat(absent.get("delta_b_minus_a").get("heart_rate_avg").isNull()).isTrue();
    }
    @Test void aiToolCallsRecheckGrantsAndNeverInheritFamilyAccess() throws Exception {
        var m=monitoring();var viewer=user();var family=family(m.owner());join(m.owner(),family,viewer);
        call("POST","/api/ai/tools/getLatestHealthData",viewer.token(),Map.of("profileId",m.profile()),403);
        call("PUT","/api/profiles/"+m.profile()+"/grants",m.owner().token(),grant(viewer,true,false,false,false,false),200);
        valid(m,0,80);var latest=call("POST","/api/ai/tools/getLatestHealthData",viewer.token(),Map.of("profileId",m.profile()),200);
        assertThat(latest.toString()).doesNotContain("credential","storage_ref","device_id","payload_hash");assertThat(latest.get("data").get("data_state").asText()).isEqualTo("CURRENT");
        testClock.advance(20);var stale=call("POST","/api/ai/tools/getLatestHealthData",viewer.token(),Map.of("profileId",m.profile()),200).get("data");
        assertThat(stale.get("data_state").asText()).isEqualTo("STALE");assertThat(stale.get("measurement").isNull()).isTrue();
        call("DELETE","/api/profiles/"+m.profile()+"/grants/"+viewer.id(),m.owner().token(),null,204);
        call("POST","/api/ai/tools/getLatestHealthData",viewer.token(),Map.of("profileId",m.profile()),403);
    }
    @Test void aiToolsRejectUnknownCommandsSqlOversizedRangesAndUnboundedHistory() throws Exception {
        var u=user();var p=profile(u);var start=Times.now(testClock).minusDays(1);var end=Times.now(testClock);
        call("POST","/api/ai/tools/runSql",u.token(),Map.of("sql","SELECT * FROM user_accounts"),400);
        call("POST","/api/ai/tools/getHealthStatistics",u.token(),Map.of("profileId",p,"from",start,"to",end,"sql","SELECT 1"),400);
        call("POST","/api/ai/tools/getHealthStatistics",u.token(),Map.of("profileId",p,"from",start.minusDays(31),"to",end),400);
        call("POST","/api/ai/tools/getHealthHistory",u.token(),Map.of("profileId",p,"from",start,"to",end,"limit",201),400);
        call("POST","/api/ai/tools/getLatestHealthData",u.token(),Map.of("profileId",p,"from",start),400);
        var empty=call("POST","/api/ai/tools/getAlertHistory",u.token(),Map.of("profileId",p,"from",start,"to",end),200).get("data");assertThat(empty.get("items").isEmpty()).isTrue();
    }
    @Test void conversationOwnershipAndRedactionProtectBothQuestionAndAnswerAfterRevocation() throws Exception {
        var owner=user();var viewer=user();var stranger=user();var p=profile(owner);call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        var a=auth.authenticate(viewer.token()).orElseThrow();UUID id=Db.uuid(conversations.create(a),"conversation_id");
        var turn=conversations.begin(a,id,"Private health question",java.util.List.of(p));conversations.complete(a,id,turn,new AiGateway.Reply("Private health answer","COMPLETED",java.util.List.of(p)));
        call("GET","/api/ai/conversations/"+id+"/messages",stranger.token(),null,404);call("DELETE","/api/ai/conversations/"+id,stranger.token(),null,404);
        assertThat(call("GET","/api/ai/conversations/"+id+"/messages",viewer.token(),null,200).toString()).contains("Private health answer");
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);
        String redacted=call("GET","/api/ai/conversations/"+id+"/messages",viewer.token(),null,200).toString();assertThat(redacted).contains("REDACTED").doesNotContain("Private health question","Private health answer",p.toString());
        var next=conversations.begin(a,id,"General question",java.util.List.of());assertThat(next.history()).isEmpty();conversations.fail(a,id,next.messageId());
    }
    @Test void pendingConversationCannotRaceAndFinalAnswerChecksRevocationAndLogout() throws Exception {
        var owner=user();var viewer=user();var p=profile(owner);call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        var a=auth.authenticate(viewer.token()).orElseThrow();UUID id=Db.uuid(conversations.create(a),"conversation_id");var turn=conversations.begin(a,id,"Question",java.util.List.of(p));
        assertThatThrownBy(()->conversations.begin(a,id,"Race",java.util.List.of(p))).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).status()).isEqualTo(409);
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);
        assertThatThrownBy(()->conversations.complete(a,id,turn,new AiGateway.Reply("Must not save","COMPLETED",java.util.List.of(p)))).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).status()).isEqualTo(403);
        conversations.fail(a,id,turn.messageId());assertThat(db.count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=:id AND role='ASSISTANT'",params("id",id))).isZero();
        var general=conversations.begin(a,id,"General",java.util.List.of());auth.logout(a);
        assertThatThrownBy(()->conversations.complete(a,id,general,new AiGateway.Reply("Must not save","COMPLETED",java.util.List.of()))).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).status()).isEqualTo(401);
    }
    @Test void conversationArchivePaginationDeletionAndPendingRecoveryAreExplicit() throws Exception {
        var u=user();var a=auth.authenticate(u.token()).orElseThrow();UUID id=Db.uuid(conversations.create(a),"conversation_id");var first=conversations.begin(a,id,"First",java.util.List.of());
        testClock.advance(181);var second=conversations.begin(a,id,"Second",java.util.List.of());
        assertThatThrownBy(()->conversations.complete(a,id,first,new AiGateway.Reply("Expired","COMPLETED",java.util.List.of()))).isInstanceOf(ApiException.class);
        conversations.complete(a,id,second,new AiGateway.Reply("Answer","COMPLETED",java.util.List.of()));
        var page=call("GET","/api/ai/conversations/"+id+"/messages?limit=1",u.token(),null,200);assertThat(page.get("has_more").asBoolean()).isTrue();assertThat(page.get("items").get(0).get("content").asText()).isEqualTo("Answer");
        call("PATCH","/api/ai/conversations/"+id,u.token(),Map.of("archived",true),204);
        assertThatThrownBy(()->conversations.begin(a,id,"Archived",java.util.List.of())).isInstanceOf(ApiException.class);
        call("DELETE","/api/ai/conversations/"+id,u.token(),null,204);assertThat(db.count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=:id",params("id",id))).isZero();
        call("GET","/api/ai/conversations/"+id+"/messages",u.token(),null,404);
    }
    @Test void historyContextDoesNotIncludeAProfileOutsideCurrentSelectionAndDisabledAiDoesNotFakeAnswer() throws Exception {
        var u=user();var a=auth.authenticate(u.token()).orElseThrow();var p=profile(u);var q=profile(u);UUID id=Db.uuid(conversations.create(a),"conversation_id");
        var first=conversations.begin(a,id,"Profile A",java.util.List.of(p));conversations.complete(a,id,first,new AiGateway.Reply("A data","COMPLETED",java.util.List.of(p)));
        var next=conversations.begin(a,id,"Profile B",java.util.List.of(q));assertThat(next.history()).isEmpty();conversations.fail(a,id,next.messageId());
        call("POST","/api/ai/conversations/"+id+"/messages",u.token(),Map.of("question","Question","profileIds",java.util.List.of(p)),503);
    }
    private User knowledgeAdmin() throws Exception { var u=user();db.update("UPDATE user_accounts SET knowledge_admin=TRUE WHERE user_id=:id",params("id",u.id()));return u; }
    private com.fasterxml.jackson.databind.JsonNode uploadKnowledge(User u,String title,byte[] bytes,String media,int expected) throws Exception {
        var request=multipart("/api/knowledge/documents").file(new MockMultipartFile("file","../../untrusted-name.exe",media,bytes)).param("title",title).param("publisher","Test Publisher").param("version","1.0").param("sourceUrl","https://example.test/source").header("Authorization","Bearer "+u.token());
        var response=http.perform(request).andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().is(expected)).andReturn().getResponse();return json.readTree(response.getContentAsByteArray());
    }
    private UUID uploadedKnowledge(User u) throws Exception { return UUID.fromString(uploadKnowledge(u,"Signal quality", "PPG requires sensor contact.".getBytes(java.nio.charset.StandardCharsets.UTF_8),"text/plain",201).get("document_id").asText()); }
    /** Core metadata fixture only: this deliberately does not claim to execute vector indexing/search. */
    private UUID indexedKnowledgeChunk(User admin,UUID document,int index) throws Exception {
        db.update("UPDATE knowledge_documents SET index_state='INDEXED' WHERE document_id=:id",params("id",document));UUID chunk=UUID.randomUUID();
        db.update("INSERT INTO document_chunks(chunk_id,document_id,chunk_index,content,source_page,embedding_model,embedding_dimensions) VALUES (:id,:document,:index,'Reviewed sensor contact text',2,'fixture-only-not-a-model',3)",params("id",chunk,"document",document,"index",index));return chunk;
    }
    @Test void knowledgeAdministrationCannotBeSelfAssignedByOrdinaryAccountOrFamilyRoles() throws Exception {
        var user=user();uploadKnowledge(user,"Denied", "Text".getBytes(java.nio.charset.StandardCharsets.UTF_8),"text/plain",403);
        call("GET","/api/knowledge/documents",user.token(),null,403);
        var admin=knowledgeAdmin();UUID doc=uploadedKnowledge(admin);
        call("POST","/api/knowledge/documents/"+doc+"/review",user.token(),Map.of("decision","APPROVED"),403);
        db.update("UPDATE user_accounts SET knowledge_admin=FALSE WHERE user_id=:id",params("id",admin.id()));
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),403);
    }
    @Test void uploadedVersionsArePrivateAuditedAndMustFollowApprovalIndexPublication() throws Exception {
        var admin=knowledgeAdmin();UUID doc=uploadedKnowledge(admin);var metadata=call("GET","/api/knowledge/documents/"+doc,admin.token(),null,200);
        assertThat(metadata.toString()).doesNotContain("storage_ref","untrusted-name","index_request_session_id");assertThat(metadata.get("approval_state").asText()).isEqualTo("PENDING");
        assertThat(db.required("SELECT storage_ref FROM knowledge_documents WHERE document_id=:id",params("id",doc)).get("storage_ref").toString()).matches("[a-f0-9-]{36}\\.bin");
        call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",true),409);
        call("POST","/api/knowledge/documents/"+doc+"/index",admin.token(),null,409);
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","REJECTED"),409);
        var result=call("POST","/api/knowledge/documents/"+doc+"/index",admin.token(),null,503);assertThat(result.get("error").get("code").asText()).isEqualTo("VECTOR_UNAVAILABLE");
        assertThat(call("GET","/api/knowledge/documents/"+doc,admin.token(),null,200).get("index_state").asText()).isEqualTo("NOT_INDEXED");
        assertThat(db.count("SELECT COUNT(*) FROM audit_logs WHERE target_id=:id AND action IN ('KNOWLEDGE_UPLOADED','KNOWLEDGE_APPROVED')",params("id",doc))).isEqualTo(2);
    }
    @Test void invalidUploadDoesNotWriteMetadataAndPrivateFilesRequirePublication() throws Exception {
        var admin=knowledgeAdmin();long before=db.count("SELECT COUNT(*) FROM knowledge_documents",Map.of());
        uploadKnowledge(admin,"Bad type", "not a pdf".getBytes(java.nio.charset.StandardCharsets.UTF_8),"application/pdf",400);
        uploadKnowledge(admin,"Bad type", "Text".getBytes(java.nio.charset.StandardCharsets.UTF_8),"application/octet-stream",400);
        uploadKnowledge(admin," ", "Text".getBytes(java.nio.charset.StandardCharsets.UTF_8),"text/plain",400);
        assertThat(db.count("SELECT COUNT(*) FROM knowledge_documents",Map.of())).isEqualTo(before);
        UUID doc=uploadedKnowledge(admin);var reader=user();call("GET","/api/knowledge/documents/"+doc+"/file",reader.token(),null,403);
        var actor=auth.authenticate(admin.token()).orElseThrow();assertThat(new String(knowledge.file(actor,doc).bytes(),java.nio.charset.StandardCharsets.UTF_8)).isEqualTo("PPG requires sensor contact.");
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);indexedKnowledgeChunk(admin,doc,0);call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",true),200);
        var response=http.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get("/api/knowledge/documents/"+doc+"/file").header("Authorization","Bearer "+reader.token())).andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk()).andReturn().getResponse();
        assertThat(response.getContentAsByteArray()).isEqualTo("PPG requires sensor contact.".getBytes(java.nio.charset.StandardCharsets.UTF_8));assertThat(response.getHeader("Content-Disposition")).contains(doc.toString()).doesNotContain("untrusted-name");
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","REVOKED"),200);call("GET","/api/knowledge/documents/"+doc+"/file",reader.token(),null,403);
    }
    @Test void citationsAreRealPublishedChunksInStableOrderAndWithdrawalHidesSavedAnswer() throws Exception {
        var admin=knowledgeAdmin();UUID doc=uploadedKnowledge(admin);call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);
        var first=indexedKnowledgeChunk(admin,doc,0);var second=indexedKnowledgeChunk(admin,doc,1);var reader=user();
        call("POST","/api/knowledge/sources/check",reader.token(),Map.of("chunk_ids",java.util.List.of(first)),409);
        call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",true),200);
        var a=auth.authenticate(reader.token()).orElseThrow();UUID conversation=Db.uuid(conversations.create(a),"conversation_id");var turn=conversations.begin(a,conversation,"Sensor question",java.util.List.of());
        var reply=conversations.complete(a,conversation,turn,new AiGateway.Reply("Grounded paragraph [1] [2]","COMPLETED",java.util.List.of(),java.util.List.of(second,first)));
        var sources=json.valueToTree(reply.get("citations"));assertThat(sources.get(0).get("chunk_id").asText()).isEqualTo(second.toString());assertThat(sources.get(1).get("chunk_id").asText()).isEqualTo(first.toString());assertThat(sources.get(0).get("source_page").asInt()).isEqualTo(2);
        call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",false),200);
        var history=call("GET","/api/ai/conversations/"+conversation+"/messages",reader.token(),null,200);assertThat(history.toString()).contains("SOURCE_WITHDRAWN").doesNotContain("Grounded paragraph",first.toString(),second.toString());
        var next=conversations.begin(a,conversation,"Follow up",java.util.List.of());assertThat(next.history()).noneMatch(m->m.get("role").equals("assistant"));conversations.fail(a,conversation,next.messageId());
    }
    @Test void fabricatedOrRevokedCitationRollsBackAssistantMessage() throws Exception {
        var admin=knowledgeAdmin();UUID doc=uploadedKnowledge(admin);call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);UUID chunk=indexedKnowledgeChunk(admin,doc,0);call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",true),200);
        var reader=user();var a=auth.authenticate(reader.token()).orElseThrow();UUID conversation=Db.uuid(conversations.create(a),"conversation_id");var turn=conversations.begin(a,conversation,"Question",java.util.List.of());
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","REVOKED"),200);
        for(UUID id:java.util.List.of(chunk,UUID.randomUUID())) assertThatThrownBy(()->conversations.complete(a,conversation,turn,new AiGateway.Reply("Must not save","COMPLETED",java.util.List.of(),java.util.List.of(id)))).isInstanceOf(ApiException.class).extracting(e->((ApiException)e).status()).isEqualTo(409);
        assertThat(db.count("SELECT COUNT(*) FROM ai_messages WHERE conversation_id=:id AND role='ASSISTANT'",params("id",conversation))).isZero();
        conversations.fail(a,conversation,turn.messageId());
    }
    @Test void queuedIndexRechecksAdminSessionAndExpiresWithoutPublishingPartialContent() throws Exception {
        var admin=knowledgeAdmin();UUID doc=uploadedKnowledge(admin);call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);var actor=auth.authenticate(admin.token()).orElseThrow();
        db.update("UPDATE knowledge_documents SET index_state='INDEXING',index_attempt_id=:attempt,index_requested_by=:user,index_request_session_id=:session,index_requested_at=:now WHERE document_id=:id",params("id",doc,"attempt",UUID.randomUUID(),"user",admin.id(),"session",actor.sessionId(),"now",Times.now(testClock)));
        var job=knowledge.claimIndex().orElseThrow();auth.logout(actor);var gateway=org.mockito.Mockito.mock(KnowledgeEmbeddingGateway.class);new KnowledgeIndexJobs(knowledge,knowledgeStorage,documentParser,gateway).process(job);org.mockito.Mockito.verifyNoInteractions(gateway);
        var row=db.required("SELECT index_state,effective,last_error_code FROM knowledge_documents WHERE document_id=:id",params("id",doc));assertThat(row.get("index_state")).isEqualTo("FAILED");assertThat(row.get("effective")).isEqualTo(false);assertThat(row.get("last_error_code")).isEqualTo("ACCESS_REVOKED");
        assertThat(db.count("SELECT COUNT(*) FROM document_chunks WHERE document_id=:id",params("id",doc))).isZero();
        db.update("UPDATE knowledge_documents SET index_state='INDEXING',index_requested_at=:old WHERE document_id=:id",params("id",doc,"old",Times.now(testClock).minusMinutes(16)));assertThat(knowledge.claimIndex()).isEmpty();
        assertThat(db.required("SELECT last_error_code FROM knowledge_documents WHERE document_id=:id",params("id",doc)).get("last_error_code")).isEqualTo("INDEX_TIMEOUT");
    }
    @Test void reviewPreservesOriginalApproverAndAcceptsExplicitUtf8TextMetadata() throws Exception {
        var approver=knowledgeAdmin();var revoker=knowledgeAdmin();
        var uploaded=uploadKnowledge(approver,"UTF-8 source","Tín hiệu cần tiếp xúc ổn định.".getBytes(java.nio.charset.StandardCharsets.UTF_8),"text/plain;charset=UTF-8",201);UUID doc=UUID.fromString(uploaded.get("document_id").asText());
        assertThat(uploaded.get("media_type").asText()).isEqualTo("text/plain");
        call("POST","/api/knowledge/documents/"+doc+"/review",approver.token(),Map.of("decision","APPROVED"),200);testClock.advance(1);
        call("POST","/api/knowledge/documents/"+doc+"/review",revoker.token(),Map.of("decision","REVOKED"),200);
        assertThat(db.required("SELECT approved_by FROM knowledge_documents WHERE document_id=:id",params("id",doc)).get("approved_by")).isEqualTo(approver.id());
        UUID rejected=uploadedKnowledge(approver);call("POST","/api/knowledge/documents/"+rejected+"/review",revoker.token(),Map.of("decision","REJECTED"),200);
        assertThat(db.required("SELECT approved_by FROM knowledge_documents WHERE document_id=:id",params("id",rejected)).get("approved_by")).isNull();
        assertThat(db.count("SELECT COUNT(*) FROM audit_logs WHERE target_id=:id AND action='KNOWLEDGE_REVOKED' AND actor_user_id=:user",params("id",doc,"user",revoker.id()))).isEqualTo(1);
    }
    @Test void conversationListPagesBeyondOneHundredWithoutOtherAccountsOrDuplicates() throws Exception {
        var owner=user();var other=user();var otherActor=auth.authenticate(other.token()).orElseThrow();conversations.create(otherActor);
        for(int i=0;i<103;i++) db.update("INSERT INTO ai_conversations(conversation_id,user_id,title,created_at) VALUES (:id,:user,'Hội thoại',:at)",params("id",UUID.randomUUID(),"user",owner.id(),"at",Times.now(testClock).plusNanos(i*1000L)));
        String path="/api/ai/conversations?limit=50";var seen=new java.util.HashSet<String>();int pages=0;
        while(true) {
            var response=http.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get(java.net.URI.create(path)).header("Authorization","Bearer "+owner.token())).andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk()).andReturn().getResponse();
            var page=json.readTree(response.getContentAsByteArray());pages++;
            for(var item:page.get("items")) assertThat(seen.add(item.get("conversation_id").asText())).isTrue();
            if(!page.get("has_more").asBoolean()) break;
            var cursor=page.get("next_cursor");path="/api/ai/conversations?limit=50&beforeTime="+java.net.URLEncoder.encode(cursor.get("beforeTime").asText(),java.nio.charset.StandardCharsets.UTF_8)+"&beforeId="+cursor.get("beforeId").asText();
        }
        assertThat(seen).hasSize(103);assertThat(pages).isEqualTo(3);call("GET","/api/ai/conversations?limit=101",owner.token(),null,400);
        call("GET","/api/ai/conversations?beforeId="+UUID.randomUUID(),owner.token(),null,400);
    }
    @Test void trustedOperatorCanBootstrapAndRevokeKnowledgeAdminWithoutGrantingHealthAccess() throws Exception {
        var user=user();var manager=user();var profile=profile(manager);
        call("POST","/api/knowledge/admins",user.token(),Map.of("email",user.email(),"enabled",true),404);
        knowledgeAdmins.setByOperator(user.email().toUpperCase(java.util.Locale.ROOT),true);
        assertThat(call("GET","/api/auth/me",user.token(),null,200).get("knowledge_admin").asBoolean()).isTrue();
        call("GET","/api/knowledge/documents",user.token(),null,200);call("POST","/api/ai/tools/getLatestHealthData",user.token(),Map.of("profileId",profile),403);
        String javaExecutable=java.nio.file.Path.of(System.getProperty("java.home"),"bin",System.getProperty("os.name").startsWith("Windows")?"java.exe":"java").toString();
        var log=java.nio.file.Path.of("target/knowledge-admin-command.log").toAbsolutePath();
        var builder=new ProcessBuilder(javaExecutable,"-cp",System.getProperty("java.class.path"),"vn.familyhealth.Application","--server.port=0","--app.mqtt.enabled=false","--app.monitoring.jobs-enabled=false","--app.notifications.jobs-enabled=false","--app.realtime.jobs-enabled=false","--app.knowledge.jobs-enabled=false","--app.knowledge-admin.email="+user.email(),"--app.knowledge-admin.mode=revoke","--spring.flyway.locations=classpath:db/migration/identity,classpath:db/migration/monitoring,classpath:db/migration/alerts,classpath:db/migration/knowledge,classpath:db/migration/postgresql");
        builder.environment().put("DATABASE_URL",PG.getJdbcUrl("postgres","postgres"));builder.environment().put("DATABASE_USER","postgres");builder.environment().put("DATABASE_PASSWORD","");
        var process=builder.redirectErrorStream(true).redirectOutput(log.toFile()).start();
        try { assertThat(process.waitFor(60,java.util.concurrent.TimeUnit.SECONDS)).as("Operator command exits; see target/knowledge-admin-command.log").isTrue();assertThat(process.exitValue()).isZero(); }
        finally { if(process.isAlive()) process.destroyForcibly(); }
        assertThat(call("GET","/api/auth/me",user.token(),null,200).get("knowledge_admin").asBoolean()).isFalse();call("GET","/api/knowledge/documents",user.token(),null,403);
        assertThat(db.count("SELECT COUNT(*) FROM audit_logs WHERE target_id=:id AND actor_user_id IS NULL AND action IN ('KNOWLEDGE_ADMIN_GRANTED','KNOWLEDGE_ADMIN_REVOKED')",params("id",user.id()))).isEqualTo(2);
    }
    private byte[] coloredPdf() throws java.io.IOException {
        try(var pdf=new org.apache.pdfbox.pdmodel.PDDocument();var out=new java.io.ByteArrayOutputStream()) {
            for(var color:java.util.List.of(java.awt.Color.RED,java.awt.Color.BLUE)) {
                var page=new org.apache.pdfbox.pdmodel.PDPage();pdf.addPage(page);
                try(var content=new org.apache.pdfbox.pdmodel.PDPageContentStream(pdf,page)) { content.setNonStrokingColor(color);content.addRect(0,0,page.getMediaBox().getWidth(),page.getMediaBox().getHeight());content.fill(); }
            }
            pdf.save(out);return out.toByteArray();
        }
    }
    @Test void pdfPreviewIsAuthorizedPageAccurateBoundedAndUnavailableAfterWithdrawal() throws Exception {
        var admin=knowledgeAdmin();var reader=user();UUID doc=UUID.fromString(uploadKnowledge(admin,"Original PDF",coloredPdf(),"application/pdf",201).get("document_id").asText());
        assertThat(call("GET","/api/knowledge/documents/"+doc+"/preview",admin.token(),null,200).get("page_count").asInt()).isEqualTo(2);
        call("GET","/api/knowledge/documents/"+doc+"/preview",reader.token(),null,403);
        call("POST","/api/knowledge/documents/"+doc+"/review",admin.token(),Map.of("decision","APPROVED"),200);indexedKnowledgeChunk(admin,doc,0);call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",true),200);
        for(int page=1;page<=2;page++) {
            var response=http.perform(org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get("/api/knowledge/documents/"+doc+"/preview/pages/"+page).header("Authorization","Bearer "+reader.token())).andExpect(org.springframework.test.web.servlet.result.MockMvcResultMatchers.status().isOk()).andReturn().getResponse();
            assertThat(response.getContentType()).isEqualTo("image/png");assertThat(response.getHeader("Cache-Control")).contains("no-store");
            var image=javax.imageio.ImageIO.read(new java.io.ByteArrayInputStream(response.getContentAsByteArray()));assertThat(image.getWidth()).isLessThanOrEqualTo(1600);assertThat(image.getHeight()).isLessThanOrEqualTo(1600);
            assertThat(image.getRGB(image.getWidth()/2,image.getHeight()/2)&0xFFFFFF).isEqualTo(page==1?0xFF0000:0x0000FF);image.flush();
        }
        call("GET","/api/knowledge/documents/"+doc+"/preview/pages/3",reader.token(),null,400);
        call("PUT","/api/knowledge/documents/"+doc+"/publication",admin.token(),Map.of("effective",false),200);call("GET","/api/knowledge/documents/"+doc+"/preview/pages/1",reader.token(),null,403);
    }
    @Test void textPreviewRetainsUnicodeAndRejectsPdfPageRequests() throws Exception {
        var admin=knowledgeAdmin();UUID doc=UUID.fromString(uploadKnowledge(admin,"Unicode text","Tiếp xúc ổn định.\nNguồn gốc rõ ràng.".getBytes(java.nio.charset.StandardCharsets.UTF_8),"text/plain",201).get("document_id").asText());
        var preview=call("GET","/api/knowledge/documents/"+doc+"/preview",admin.token(),null,200);assertThat(preview.get("text").asText()).isEqualTo("Tiếp xúc ổn định.\nNguồn gốc rõ ràng.");
        call("GET","/api/knowledge/documents/"+doc+"/preview/pages/1",admin.token(),null,400);
    }
}
