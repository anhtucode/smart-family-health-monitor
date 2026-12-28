#pragma once
#include "device_core.hpp"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include <atomic>
#include <string>

namespace familyhealth {
struct Config {
    std::string device,ssid,wifiPassword,host,password,ca;
    int port=8883,sda=21,scl=22;uint32_t contactMinimum=50000;
};
Config loadConfig();
int64_t utcNow();
std::string randomUuid();
// Queue entries must own their bytes: FreeRTOS queues copy objects with memcpy.
struct Packet {
    Sample samples[SamplesPerPacket]{};
    char recording[37]{};
    uint32_t count=0,sequence=0,offset=0;
    int64_t first=0,last=0;
    Estimate estimate{};
    bool endRecording=false,endSession=false;
};
class Sensor {
    Config config_;QueueHandle_t packets_=nullptr;
    std::atomic<bool> ready_{false},fault_{false},start_{false},stop_{false},cancel_{false};
    std::atomic<int64_t> epoch_{0};
    static void task(void* self);
    void run();
public:
    explicit Sensor(const Config& config):config_(config) {}
    void launch();
    bool ready() const { return ready_.load()&&!fault_.load(); }
    bool fault() const { return fault_.load(); }
    void start(int64_t epoch) { epoch_=epoch;stop_=false;cancel_=false;start_=true; }
    void stop() { stop_=true; }
    void cancel();
    bool receive(Packet& packet) { return xQueueReceive(packets_,&packet,0)==pdTRUE; }
};
}
