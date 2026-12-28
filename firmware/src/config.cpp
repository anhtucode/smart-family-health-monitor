#include "runtime.hpp"
#include "cJSON.h"
#include "nvs.h"
#include "esp_random.h"
#include <algorithm>
#include <cctype>
#include <cstdio>
#include <memory>
#include <stdexcept>
#include <sys/time.h>

namespace familyhealth {
int64_t utcNow() { timeval t{};gettimeofday(&t,nullptr);return int64_t(t.tv_sec)*1000000+t.tv_usec; }
std::string randomUuid() {
    uint8_t b[16];esp_fill_random(b,sizeof(b));b[6]=(b[6]&15)|64;b[8]=(b[8]&63)|128;
    char out[37];std::snprintf(out,sizeof(out),"%02x%02x%02x%02x-%02x%02x-%02x%02x-%02x%02x-%02x%02x%02x%02x%02x%02x",b[0],b[1],b[2],b[3],b[4],b[5],b[6],b[7],b[8],b[9],b[10],b[11],b[12],b[13],b[14],b[15]);return out;
}
Config loadConfig() {
    nvs_handle_t handle; if(nvs_open("fh",NVS_READONLY,&handle)!=ESP_OK) throw std::runtime_error("Missing private NVS config");
    size_t size=0;auto rc=nvs_get_blob(handle,"config",nullptr,&size);
    if(rc!=ESP_OK||size==0||size>8192) { nvs_close(handle);throw std::runtime_error("Invalid private NVS config"); }
    std::string data(size,'\0');rc=nvs_get_blob(handle,"config",data.data(),&size);nvs_close(handle);
    if(rc!=ESP_OK||data.find('\0')!=std::string::npos) throw std::runtime_error("Invalid private NVS bytes");
    std::unique_ptr<cJSON,decltype(&cJSON_Delete)> json(cJSON_ParseWithLengthOpts(data.c_str(),data.size()+1,nullptr,1),cJSON_Delete);
    if(!json||!cJSON_IsObject(json.get())) throw std::runtime_error("Invalid private NVS JSON");
    auto string=[&](const char* key,size_t low,size_t high) { auto p=cJSON_GetObjectItemCaseSensitive(json.get(),key);if(!cJSON_IsString(p)||!p->valuestring) throw std::runtime_error("Missing config string");std::string v=p->valuestring;if(v.size()<low||v.size()>high) throw std::runtime_error("Invalid config string");return v; };
    auto integer=[&](const char* key,int low,int high,int fallback) { auto p=cJSON_GetObjectItemCaseSensitive(json.get(),key);if(!p)return fallback;if(!cJSON_IsNumber(p)||p->valuedouble<low||p->valuedouble>high||p->valuedouble!=p->valueint)throw std::runtime_error("Invalid config integer");return p->valueint; };
    Config c;c.device=string("device_id",36,36);if(!uuid(c.device)) throw std::runtime_error("Invalid device UUID");
    std::transform(c.device.begin(),c.device.end(),c.device.begin(),[](unsigned char x){return std::tolower(x);});
    c.ssid=string("wifi_ssid",1,32);c.wifiPassword=string("wifi_password",8,63);c.host=string("mqtt_host",1,253);c.password=string("mqtt_password",32,256);c.ca=string("ca_cert",64,6144);
    if(c.host.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")!=std::string::npos||c.host.front()=='.'||c.host.back()=='.'||c.ca.find("-----BEGIN CERTIFICATE-----")==std::string::npos) throw std::runtime_error("Invalid broker hostname/CA");
    c.port=integer("mqtt_port",1,65535,8883);c.sda=integer("sda",0,33,21);c.scl=integer("scl",0,33,22);
    // esp32dev: exclude flash pins 6..11, UART 1/3 and bootstrapping pins.
    auto pin=[](int p) { return p==4||p==13||p==14||p==16||p==17||p==18||p==19||p==21||p==22||p==23||p==25||p==26||p==27||p==32||p==33; };
    if(c.sda==c.scl||!pin(c.sda)||!pin(c.scl))throw std::runtime_error("Unsupported I2C pins");
    c.contactMinimum=integer("contact_ir_min",1,262000,50000);return c;
}
}
