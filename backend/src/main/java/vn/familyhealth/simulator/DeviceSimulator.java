package vn.familyhealth.simulator;

import java.nio.file.*;
import java.time.*;
import java.util.*;
import java.util.concurrent.*;
import com.fasterxml.jackson.databind.*;
import org.eclipse.paho.client.mqttv3.*;
import org.eclipse.paho.client.mqttv3.persist.MemoryPersistence;
import vn.familyhealth.device.*;

/** Synthetic protocol test device. It does not emulate sensor accuracy. */
public final class DeviceSimulator implements AutoCloseable {
    public record Config(String broker_uri,UUID device_id,String mqtt_password,String ca_file) {}
    private final Config config;private final ObjectMapper json=new ObjectMapper().findAndRegisterModules();
    private final ScheduledExecutorService worker=Executors.newSingleThreadScheduledExecutor();
    private final Map<UUID,DeviceProtocol.Ack> acknowledgements=new LinkedHashMap<>();
    private final UUID connection=UUID.randomUUID();private final MqttClient client;
    private UUID session,assignment;private long sequence;private boolean closed;
    private UUID recording;private OffsetDateTime recordingStart;private long rawSequence,rawOffset;
    public DeviceSimulator(Config config) throws MqttException {
        if(config.broker_uri()==null || !config.broker_uri().startsWith("ssl://") || config.device_id()==null || config.mqtt_password()==null || config.mqtt_password().isBlank()) throw new IllegalArgumentException("Simulator requires MQTT/TLS and device credentials");
        this.config=config;client=new MqttClient(config.broker_uri(),config.device_id()+"-simulator",new MemoryPersistence());client.setTimeToWait(5000);
    }
    public void start() throws Exception {
        client.setCallback(new MqttCallback() {
            @Override public void connectionLost(Throwable error) { worker.execute(()->{ session=null;assignment=null; }); }
            @Override public void deliveryComplete(IMqttDeliveryToken token) {}
            @Override public void messageArrived(String topic,MqttMessage message) {
                byte[] payload=message.getPayload().clone();if(message.isRetained()) return;
                worker.execute(()->{ try { command(json.readTree(payload)); } catch(Exception e) { System.err.println("Simulator: command could not be processed"); } });
            }
        });
        var options=new MqttConnectOptions();options.setUserName(config.device_id().toString());options.setPassword(config.mqtt_password().toCharArray());
        options.setConnectionTimeout(5);options.setKeepAliveInterval(15);options.setCleanSession(true);options.setHttpsHostnameVerificationEnabled(true);
        options.setSocketFactory(MqttConnection.trust(config.ca_file()==null?"":config.ca_file()));
        options.setWill(topic("status"),json.writeValueAsBytes(status("OFFLINE")),1,false);
        client.connect(options);client.subscribe(topic("commands"),1);
        publish("status",status("ONLINE"));
        worker.scheduleWithFixedDelay(()->safe(()->publish("status",status("ONLINE"))),10,10,TimeUnit.SECONDS);
        worker.scheduleWithFixedDelay(()->safe(this::measurement),1,1,TimeUnit.SECONDS);
    }
    private DeviceProtocol.Status status(String state) { return new DeviceProtocol.Status(1,config.device_id(),connection,state,OffsetDateTime.now(ZoneOffset.UTC),"SIMULATOR-SYNTHETIC-1"); }
    private void command(JsonNode payload) throws Exception {
        if(payload.path("schema_version").asInt()!=1 || !config.device_id().toString().equals(payload.path("device_id").asText())) return;
        UUID id=UUID.fromString(payload.required("command_id").asText());
        var previous=acknowledgements.get(id);if(previous!=null) { publish("events",previous);return; }
        if(!OffsetDateTime.parse(payload.required("expires_at").asText()).isAfter(OffsetDateTime.now(ZoneOffset.UTC))) return;
        UUID target=UUID.fromString(payload.required("session_id").asText());UUID targetAssignment=UUID.fromString(payload.required("assignment_id").asText());
        String type=payload.path("type").asText();boolean accepted=false;
        if(type.equals("START") && session==null) {
            session=target;assignment=targetAssignment;sequence=0;recording=UUID.randomUUID();recordingStart=OffsetDateTime.now(ZoneOffset.UTC);rawSequence=0;rawOffset=0;accepted=true;
        } else if(type.equals("STOP") && target.equals(session) && targetAssignment.equals(assignment)) { raw(true);session=null;assignment=null;accepted=true; }
        var ack=new DeviceProtocol.Ack(1,config.device_id(),id,targetAssignment,target,accepted,type.equals("START") && accepted?recordingStart:OffsetDateTime.now(ZoneOffset.UTC));
        if(acknowledgements.size()>=1000) acknowledgements.remove(acknowledgements.keySet().iterator().next());
        acknowledgements.put(id,ack);publish("events",ack);
    }
    private void measurement() throws Exception {
        if(session==null || !client.isConnected()) return;
        var m=new DeviceProtocol.Measurement(1,config.device_id(),assignment,session,UUID.randomUUID().toString(),sequence++,OffsetDateTime.now(ZoneOffset.UTC),72+2*Math.sin(sequence/10.0),98.0,"VALID",true);
        publish("telemetry/measurements",m);
        raw(false);
    }
    private void raw(boolean last) throws Exception {
        long available=Duration.between(recordingStart,OffsetDateTime.now(ZoneOffset.UTC)).toNanos()/10_000_000L-rawOffset;
        if(available<=0 && last) { Thread.sleep(11);available=Duration.between(recordingStart,OffsetDateTime.now(ZoneOffset.UTC)).toNanos()/10_000_000L-rawOffset; }
        int count=(int)Math.min(4096,available);if(count<=0) return;
        var samples=new ArrayList<DeviceProtocol.Sample>();
        for(int i=0;i<count;i++) { double angle=(rawOffset+i)*2*Math.PI/100; samples.add(new DeviceProtocol.Sample((int)(80000+2000*Math.sin(angle)),(int)(92000+2400*Math.sin(angle)))); }
        var chunk=new DeviceProtocol.PpgChunk(1,config.device_id(),session,recording,rawSequence,100.0,rawOffset,recordingStart.plusNanos(rawOffset*10_000_000L),count,samples,PpgCodec.checksum(PpgCodec.encode(samples)),last,last?rawOffset+count:null);
        publish("telemetry/ppg-chunks",chunk);rawSequence++;rawOffset+=count;
    }
    private String topic(String path) { return "devices/"+config.device_id()+"/"+path; }
    private void publish(String path,Object payload) throws Exception { client.publish(topic(path),json.writeValueAsBytes(payload),1,false); }
    private interface Action { void run() throws Exception; }
    private void safe(Action action) { try { action.run(); } catch(Exception e) { System.err.println("Simulator: MQTT delivery failed"); } }
    @Override public synchronized void close() {
        if(closed) return;closed=true;worker.shutdownNow();
        try { if(client.isConnected()) { publish("status",status("OFFLINE"));client.disconnect(1000); }client.close(); } catch(Exception ignored) { /* Broker LWT handles an abrupt disconnect. */ }
    }
    public static void main(String[] args) throws Exception {
        if(args.length!=1 || args[0].equals("--help")) {
            System.out.println("SYNTHETIC DEVICE — software testing only. Usage: DeviceSimulator <private-config.json>");return;
        }
        var mapper=new ObjectMapper().findAndRegisterModules();var document=mapper.readTree(Files.readAllBytes(Path.of(args[0])));
        var config=mapper.treeToValue(document.has("simulator_config")?document.get("simulator_config"):document,Config.class);
        var simulator=new DeviceSimulator(config);Runtime.getRuntime().addShutdownHook(new Thread(simulator::close));
        simulator.start();System.out.println("Synthetic MQTT/TLS device connected. Use the app/API to start and stop monitoring. Ctrl+C to stop.");
    }
}
