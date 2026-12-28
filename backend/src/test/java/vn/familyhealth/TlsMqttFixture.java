package vn.familyhealth;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import io.moquette.broker.Server;
import io.moquette.broker.config.MemoryConfig;
import io.moquette.broker.security.IAuthorizatorPolicy;
import io.moquette.broker.subscriptions.Topic;
import vn.familyhealth.auth.Tokens;

/** Isolated TLS broker with real authentication and per-device topic ACL. */
final class TlsMqttFixture implements AutoCloseable {
    final Server broker=new Server();
    final Map<String,String> credentials=new ConcurrentHashMap<>();
    final String backendPassword=Tokens.generate();final Path certificate;
    final Path keyStore;final String keyStorePassword;
    TlsMqttFixture() {
        try {
            Path directory=Path.of("target","mqtt-test",UUID.randomUUID().toString()).toAbsolutePath();Files.createDirectories(directory);
            Path store=directory.resolve("server.jks");certificate=directory.resolve("ca.pem");String password=Tokens.generate();
            keyStore=store;keyStorePassword=password;
            run(directory,"-genkeypair","-alias","broker","-keyalg","RSA","-keysize","2048","-validity","2","-dname","CN=localhost","-ext","SAN=dns:localhost","-storetype","JKS","-keystore",store.toString(),"-storepass",password,"-keypass",password,"-noprompt");
            run(directory,"-exportcert","-rfc","-alias","broker","-keystore",store.toString(),"-storepass",password,"-file",certificate.toString());
            credentials.put("backend-service",backendPassword);
            var p=new Properties();p.setProperty("host","127.0.0.1");p.setProperty("port","disabled");p.setProperty("websocket_port","disabled");p.setProperty("ssl_port","0");
            p.setProperty("jks_path",store.toString());p.setProperty("key_store_password",password);p.setProperty("key_manager_password",password);
            p.setProperty("allow_anonymous","false");p.setProperty("persistence_enabled","false");p.setProperty("telemetry_enabled","false");
            p.setProperty("netty.mqtt.message_size","262144");
            broker.startServer(new MemoryConfig(p),List.of(),null,(client,user,secret)->user!=null && secret!=null && credentials.containsKey(user) &&
                credentials.get(user).equals(new String(secret,StandardCharsets.UTF_8)) && (user.equals("backend-service")?client.equals("family-health-backend"):client.startsWith(user+"-")),new IAuthorizatorPolicy() {
                @Override public boolean canRead(Topic t,String user,String client) {
                    String topic=t.toString();
                    return "backend-service".equals(user)? Set.of("devices/+/status","devices/+/events","devices/+/telemetry/measurements","devices/+/telemetry/ppg-chunks").contains(topic) || topic.matches("devices/[^/]+/(status|events|telemetry/measurements|telemetry/ppg-chunks)") : topic.equals("devices/"+user+"/commands");
                }
                @Override public boolean canWrite(Topic t,String user,String client) {
                    String topic=t.toString();
                    return "backend-service".equals(user)?topic.matches("devices/[^/]+/commands"):Set.of("devices/"+user+"/status","devices/"+user+"/events","devices/"+user+"/telemetry/measurements","devices/"+user+"/telemetry/ppg-chunks").contains(topic);
                }
            });
        } catch(Exception e) { throw new IllegalStateException("Cannot start TLS test broker",e); }
    }
    String uri() { return "ssl://localhost:"+broker.getSslPort(); }
    private void run(Path directory,String... arguments) throws Exception {
        String tool=System.getProperty("os.name").startsWith("Windows")?"keytool.exe":"keytool";
        var command=new ArrayList<String>();command.add(Path.of(System.getProperty("java.home"),"bin",tool).toString());command.addAll(List.of(arguments));
        var process=new ProcessBuilder(command).redirectErrorStream(true).redirectOutput(directory.resolve("keytool.log").toFile()).start();
        if(!process.waitFor(30,java.util.concurrent.TimeUnit.SECONDS)) { process.destroyForcibly();throw new IOException("Test certificate creation timed out"); }
        if(process.exitValue()!=0) throw new IOException("Test certificate creation failed");
    }
    @Override public void close() { broker.stopServer(); }
}
