#include "runtime.hpp"
#include "driver/i2c.h"
#include "esp_timer.h"
#include <algorithm>
#include <cstring>
#include <type_traits>
#include <stdexcept>

namespace familyhealth {
namespace {
constexpr i2c_port_t Port=I2C_NUM_0;constexpr uint8_t Address=0x57;
void write(uint8_t reg,uint8_t value) { uint8_t bytes[]={reg,value};if(i2c_master_write_to_device(Port,Address,bytes,sizeof(bytes),pdMS_TO_TICKS(50))!=ESP_OK)throw std::runtime_error("I2C write"); }
void read(uint8_t reg,uint8_t* bytes,size_t size) { if(i2c_master_write_read_device(Port,Address,&reg,1,bytes,size,pdMS_TO_TICKS(50))!=ESP_OK)throw std::runtime_error("I2C read"); }
uint8_t read(uint8_t reg) { uint8_t v;read(reg,&v,1);return v; }
void reset() {
    if(read(0xff)!=0x15)throw std::runtime_error("MAX30102 part ID");
    write(0x09,0x40);int tries=0;while(read(0x09)&0x40) { if(++tries>100)throw std::runtime_error("MAX30102 reset");vTaskDelay(pdMS_TO_TICKS(2)); }
    write(0x09,0x83);write(0x04,0);write(0x05,0);write(0x06,0);
    write(0x02,0);write(0x03,0);write(0x08,0x40);write(0x0a,0x27);write(0x0c,0x3c);write(0x0d,0x3c);
}
}
void Sensor::launch() {
    static_assert(std::is_trivially_copyable<Packet>::value,"FreeRTOS queue requires plain owned data");
    packets_=xQueueCreate(8,sizeof(Packet));if(!packets_||xTaskCreate(task,"max30102",8192,this,6,nullptr)!=pdPASS)throw std::runtime_error("Sensor task allocation");
}
void Sensor::cancel() { cancel_=true;stop_=false;start_=false; }
void Sensor::task(void* p) { static_cast<Sensor*>(p)->run(); }
void Sensor::run() {
    i2c_config_t bus{};bus.mode=I2C_MODE_MASTER;bus.sda_io_num=static_cast<gpio_num_t>(config_.sda);bus.scl_io_num=static_cast<gpio_num_t>(config_.scl);bus.sda_pullup_en=GPIO_PULLUP_ENABLE;bus.scl_pullup_en=GPIO_PULLUP_ENABLE;bus.master.clk_speed=400000;
    if(i2c_param_config(Port,&bus)!=ESP_OK||i2c_driver_install(Port,bus.mode,0,0,0)!=ESP_OK) { fault_=true;vTaskDelete(nullptr);return; }
    bool initialized=false,running=false;int64_t retry=0,lastPoll=0,lastSample=0,first=0;uint64_t sessionSamples=0;uint32_t offset=0,sequence=0;
    std::string recording;SignalWindow window(config_.contactMinimum);Packet packet;
    auto emit=[&](bool finalRecording,bool finalSession) {
        packet.endRecording=finalRecording;packet.endSession=finalSession;
        if(xQueueSend(packets_,&packet,0)!=pdTRUE)throw std::runtime_error("Sensor queue full");
        packet=Packet{};
    };
    auto fault=[&]() { ready_=false;fault_=true;running=false;initialized=false;start_=false;stop_=false;packet=Packet{};retry=esp_timer_get_time()+5000000;try{write(0x09,0x83);}catch(...){} };
    for(;;) {
        try {
            if(cancel_.exchange(false)) { if(initialized)write(0x09,0x83);running=false;packet=Packet{};start_=false;stop_=false; }
            if(!initialized&&esp_timer_get_time()>=retry) { reset();initialized=true;fault_=false;ready_=true; }
            if(initialized&&start_.exchange(false)) {
                write(0x09,0x83);write(0x04,0);write(0x05,0);write(0x06,0);window.reset();recording=randomUuid();packet=Packet{};offset=sequence=0;sessionSamples=0;
                first=std::max(epoch_.load(),utcNow())+SampleMicros;lastPoll=lastSample=esp_timer_get_time();write(0x09,0x03);running=true;
            }
            if(running) {
                bool stopping=stop_.exchange(false);if(stopping)write(0x09,0x83);
                int64_t mono=esp_timer_get_time();if(mono-lastPoll>800000)throw std::runtime_error("Sensor polling gap");lastPoll=mono;
                uint8_t pointers[3];read(0x04,pointers,3);if((pointers[1]&31)!=0)throw std::runtime_error("Sensor FIFO overflow");
                unsigned count=(pointers[0]-pointers[2])&31;
                for(unsigned i=0;i<count;i++) {
                    uint8_t b[6];read(0x07,b,sizeof(b));Sample sample{uint32_t(b[0]&3)<<16|uint32_t(b[1])<<8|b[2],uint32_t(b[3]&3)<<16|uint32_t(b[4])<<8|b[5]};
                    if(packet.count==0) { std::memcpy(packet.recording,recording.c_str(),37);packet.offset=offset;packet.sequence=sequence;packet.first=first+sessionSamples*SampleMicros; }
                    packet.samples[packet.count++]=sample;packet.last=first+sessionSamples*SampleMicros;window.push(sample);++offset;++sessionSamples;lastSample=mono;
                    if(packet.count==SamplesPerPacket||offset==SamplesPerRecording) {
                        packet.estimate=window.estimate();bool end=offset==SamplesPerRecording;emit(end,false);++sequence;
                        if(end) { recording=randomUuid();offset=sequence=0; }
                    }
                }
                if(stopping) { if(packet.count)packet.estimate=window.estimate();emit(true,true);running=false; }
                else if(mono-lastSample>2000000)throw std::runtime_error("Sensor produced no samples");
            }
        } catch(...) { fault(); }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
}
