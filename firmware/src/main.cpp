#include "runtime.hpp"
#include "mqtt_client.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_netif_sntp.h"
#include "esp_wifi.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "mbedtls/sha256.h"
#include <algorithm>
#include <atomic>
#include <cstring>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <utility>

using namespace familyhealth;
namespace {
std::atomic<bool> wifiUp{false};
void wifiEvent(void*,esp_event_base_t base,int32_t id,void*) {
    if(base==WIFI_EVENT&&(id==WIFI_EVENT_STA_START||id==WIFI_EVENT_STA_DISCONNECTED)) { wifiUp=false;esp_wifi_connect(); }
    if(base==IP_EVENT&&id==IP_EVENT_STA_GOT_IP)wifiUp=true;
}
void connectWifi(const Config& c) {
    ESP_ERROR_CHECK(esp_netif_init());ESP_ERROR_CHECK(esp_event_loop_create_default());esp_netif_create_default_wifi_sta();
    wifi_init_config_t init=WIFI_INIT_CONFIG_DEFAULT();ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT,ESP_EVENT_ANY_ID,wifiEvent,nullptr));ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT,IP_EVENT_STA_GOT_IP,wifiEvent,nullptr));
    wifi_config_t cfg{};std::memcpy(cfg.sta.ssid,c.ssid.data(),c.ssid.size());std::memcpy(cfg.sta.password,c.wifiPassword.data(),c.wifiPassword.size());cfg.sta.threshold.authmode=WIFI_AUTH_WPA2_PSK;cfg.sta.pmf_cfg.capable=true;
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA,&cfg));ESP_ERROR_CHECK(esp_wifi_start());
    esp_sntp_config_t time=ESP_NETIF_SNTP_DEFAULT_CONFIG("pool.ntp.org");time.start=false;
    ESP_ERROR_CHECK(esp_netif_sntp_init(&time));
    while(!wifiUp)vTaskDelay(pdMS_TO_TICKS(250));
    ESP_ERROR_CHECK(esp_netif_sntp_start());
    if(esp_netif_sntp_sync_wait(pdMS_TO_TICKS(60000))!=ESP_OK)throw std::runtime_error("NTP sync required before TLS");
}
std::string hash(const std::vector<uint8_t>& bytes) {
    uint8_t digest[32];if(mbedtls_sha256(bytes.data(),bytes.size(),digest,0)!=0)throw std::runtime_error("SHA256 failure");
    constexpr char hex[]="0123456789abcdef";std::string out(64,'0');for(size_t i=0;i<32;i++){out[2*i]=hex[digest[i]>>4];out[2*i+1]=hex[digest[i]&15];}return out;
}
struct Event { int type=0,id=0;bool ok=true; };
struct Input { uint16_t size=0;char bytes[2049]{}; };
struct Transport {
    esp_mqtt_client_handle_t client=nullptr;
    QueueHandle_t events=nullptr,commands=nullptr;
    std::atomic<bool> broken{false},connected{false};
    std::string commandTopic;
    Input partial;int offset=0,total=0;bool accepting=false;
    Transport() { events=xQueueCreate(32,sizeof(Event));commands=xQueueCreate(4,sizeof(Input));if(!events||!commands)throw std::runtime_error("MQTT queue allocation"); }
    ~Transport() { if(client) { esp_mqtt_client_stop(client);esp_mqtt_client_destroy(client); }if(events)vQueueDelete(events);if(commands)vQueueDelete(commands); }
    static void callback(void* arg,esp_event_base_t,int32_t id,void* raw) {
        auto& self=*static_cast<Transport*>(arg);auto e=static_cast<esp_mqtt_event_handle_t>(raw);
        if(id==MQTT_EVENT_DATA) {
            if(e->current_data_offset==0) {
                self.accepting=e->qos==1&&!e->retain&&e->total_data_len>0&&e->total_data_len<=2048&&e->topic&&e->topic_len==int(self.commandTopic.size())&&std::memcmp(e->topic,self.commandTopic.data(),e->topic_len)==0;
                self.offset=0;self.total=e->total_data_len;
            }
            if(!self.accepting)return;
            if(e->current_data_offset!=self.offset||e->data_len<0||e->total_data_len!=self.total||self.offset+e->data_len>self.total) { self.accepting=false;return; }
            std::memcpy(self.partial.bytes+self.offset,e->data,e->data_len);self.offset+=e->data_len;
            if(self.offset==self.total) { self.partial.size=self.total;self.partial.bytes[self.total]=0;if(xQueueSend(self.commands,&self.partial,0)!=pdTRUE)self.broken=true;self.accepting=false; }
            return;
        }
        if(id==MQTT_EVENT_DISCONNECTED||id==MQTT_EVENT_ERROR||id==MQTT_EVENT_DELETED)self.broken=true;
        if(id==MQTT_EVENT_CONNECTED)self.connected=true;
        if(id==MQTT_EVENT_DISCONNECTED)self.connected=false;
        if(id==MQTT_EVENT_CONNECTED||id==MQTT_EVENT_DISCONNECTED||id==MQTT_EVENT_SUBSCRIBED||id==MQTT_EVENT_PUBLISHED) {
            Event event{int(id),e->msg_id,true};
            if(id==MQTT_EVENT_SUBSCRIBED)event.ok=e->data_len==1&&e->data&&uint8_t(e->data[0])==1;
            if(xQueueSend(self.events,&event,0)!=pdTRUE)self.broken=true;
        }
    }
    int publish(const std::string& topic,const std::string& payload) {
        int message=esp_mqtt_client_enqueue(client,topic.c_str(),payload.c_str(),payload.size(),1,0,true);
        if(message<0) { broken=true;throw std::runtime_error("MQTT outbox unavailable"); }return message;
    }
};
void runConnection(const Config& config,Sensor& sensor) {
    Control control;const auto connection=randomUuid();const auto root="devices/"+config.device;
    const auto statusTopic=root+"/status",eventTopic=root+"/events",rawTopic=root+"/telemetry/ppg-chunks",measureTopic=root+"/telemetry/measurements";
    auto will=statusJson(config.device,connection,false,0);Transport transport;
    transport.commandTopic=root+"/commands";
    esp_mqtt_client_config_t cfg{};cfg.broker.address.hostname=config.host.c_str();cfg.broker.address.port=config.port;cfg.broker.address.transport=MQTT_TRANSPORT_OVER_SSL;
    cfg.broker.verification.certificate=config.ca.c_str();cfg.broker.verification.skip_cert_common_name_check=false;
    cfg.credentials.username=config.device.c_str();cfg.credentials.client_id=config.device.c_str();cfg.credentials.authentication.password=config.password.c_str();
    cfg.session.protocol_ver=MQTT_PROTOCOL_V_3_1_1;cfg.session.keepalive=15;cfg.session.message_retransmit_timeout=2000;
    cfg.session.last_will.topic=statusTopic.c_str();cfg.session.last_will.msg=will.c_str();cfg.session.last_will.msg_len=will.size();cfg.session.last_will.qos=1;cfg.session.last_will.retain=0;
    cfg.network.disable_auto_reconnect=true;cfg.network.timeout_ms=5000;cfg.buffer.size=4096;cfg.buffer.out_size=4096;cfg.outbox.limit=32768;
    transport.client=esp_mqtt_client_init(&cfg);if(!transport.client)throw std::runtime_error("MQTT allocation failed");
    ESP_ERROR_CHECK(esp_mqtt_client_register_event(transport.client,MQTT_EVENT_ANY,Transport::callback,&transport));
    if(esp_mqtt_client_start(transport.client)!=ESP_OK)throw std::runtime_error("MQTT start failed");
    bool subscribed=false,announced=false,draining=false,finalPublished=false;int subscribeMessage=-1,onlineMessage=-1,finalMessage=-1;
    int64_t heartbeat=0,lastHeartbeat=0,lastAt=0,begin=esp_timer_get_time();uint64_t measureSequence=0;std::optional<Packet> held;
    auto publishRaw=[&](const Packet& p,bool final) { return transport.publish(rawTopic,rawJson(config.device,control.active()->session,p.recording,p.sequence,p.offset,p.first,p.samples,p.count,final,hash)); };
    auto stopAck=[&]() {
        auto reply=control.stopped(std::max(utcNow(),lastAt));if(reply.empty())throw std::runtime_error("STOP expired before raw drain");
        control.stopAckQueued(transport.publish(eventTopic,reply));draining=false;
    };
    try {
        while(wifiUp&&!transport.broken) {
            int64_t now=utcNow(),mono=esp_timer_get_time();
            if(!announced&&mono-begin>15000000)throw std::runtime_error("MQTT readiness timeout");
            Event event;
            while(xQueueReceive(transport.events,&event,0)==pdTRUE) {
                if(event.type==MQTT_EVENT_CONNECTED) {
                    subscribeMessage=esp_mqtt_client_subscribe_single(transport.client,transport.commandTopic.c_str(),1);if(subscribeMessage<0)throw std::runtime_error("MQTT subscribe failed");
                }
                if(event.type==MQTT_EVENT_SUBSCRIBED&&event.id==subscribeMessage) {
                    if(!event.ok) { throw std::runtime_error("MQTT QoS1 subscription refused"); }
                    subscribed=true;
                    lastHeartbeat=now;onlineMessage=transport.publish(statusTopic,statusJson(config.device,connection,true,now));heartbeat=mono;
                }
                if(event.type==MQTT_EVENT_PUBLISHED) {
                    if(event.id==onlineMessage)announced=true;
                    if(draining&&event.id==finalMessage)finalPublished=true;
                    if(control.published(event.id,now)) {
                        Packet discarded;while(sensor.receive(discarded)){};held.reset();measureSequence=0;lastAt=0;
                        sensor.start(std::max(now,control.active()->requested));
                    }
                }
            }
            if(subscribed&&mono-heartbeat>=10000000) {
                if(now<=lastHeartbeat) { throw std::runtime_error("UTC moved backwards"); }
                lastHeartbeat=now;transport.publish(statusTopic,statusJson(config.device,connection,true,now));heartbeat=mono;
            }
            if(control.phase()!=Phase::Idle&&sensor.fault())throw std::runtime_error("MAX30102 unavailable");
            if((control.phase()==Phase::Starting&&now>=control.active()->expires)||((control.phase()==Phase::Stopping||control.phase()==Phase::StopAck)&&now>=control.stopping()->expires))throw std::runtime_error("Command deadline missed");
            Input input;
            while(xQueueReceive(transport.commands,&input,0)==pdTRUE) {
                auto command=parseCommand(std::string(input.bytes,input.size),config.device,false);if(!command||!subscribed||!announced)continue;
                auto decision=control.command(*command,now,sensor.ready());
                if(!decision.reply.empty())control.ackQueued(transport.publish(eventTopic,decision.reply),decision.newStart);
                if(decision.stopSensor)sensor.stop();
                if(decision.reconcile)throw std::runtime_error("Backend/device session divergence");
            }
            Packet p;
            while((control.phase()==Phase::Running||control.phase()==Phase::Stopping)&&sensor.receive(p)) {
                if(p.count) {
                    if(p.last>now+5000000||p.last<now-5000000)throw std::runtime_error("Sensor/network clock or backlog gap");
                    if(held) { publishRaw(*held,held->endRecording);held.reset(); }
                    lastAt=p.last;
                    transport.publish(measureTopic,measurementJson(config.device,control.active()->assignment,control.active()->session,randomUuid(),measureSequence++,p.last,p.estimate));
                    held=p;
                }
                if(p.endSession) {
                    if(control.phase()!=Phase::Stopping)throw std::runtime_error("Unexpected sensor stop");
                    finalMessage=held?publishRaw(*held,true):-1;finalPublished=finalMessage<0;held.reset();draining=true;break;
                }
                if(held&&held->endRecording) { publishRaw(*held,true);held.reset(); }
            }
            if(draining&&finalPublished&&esp_mqtt_client_get_outbox_size(transport.client)==0)stopAck();
            vTaskDelay(pdMS_TO_TICKS(10));
        }
    } catch(...) { transport.broken=true; }
    sensor.cancel();control.disconnected();
    // A graceful MQTT disconnect suppresses LWT. Send OFFLINE first when the socket
    // is usable; otherwise the broker's Will/Backend heartbeat timeout closes it.
    if(transport.connected) {
        try {
            int offline=transport.publish(statusTopic,statusJson(config.device,connection,false,0));int64_t until=esp_timer_get_time()+1000000;
            while(esp_timer_get_time()<until) { Event e;if(xQueueReceive(transport.events,&e,pdMS_TO_TICKS(20))==pdTRUE&&e.type==MQTT_EVENT_PUBLISHED&&e.id==offline)break; }
        } catch(...) {}
    }
}
}
extern "C" void app_main() {
    // Never erase NVS automatically: it contains the provisioned device identity.
    if(nvs_flash_init()!=ESP_OK) { std::puts("NVS initialization failed; provisioning required.");return; }
    try {
        auto config=loadConfig();connectWifi(config);
        // RTOS task lifetime is the device lifetime, including app_main returning.
        auto* sensor=new Sensor(config);sensor->launch();
        for(;;) {
            if(wifiUp) { try { runConnection(config,*sensor); }catch(...) { sensor->cancel(); } }
            vTaskDelay(pdMS_TO_TICKS(5000));
        }
    } catch(...) { std::puts("Device startup failed. Check private NVS, Wi-Fi and NTP; no secrets logged."); }
}
