#pragma once
#include <array>
#include <cstdint>
#include <functional>
#include <optional>
#include <string>
#include <vector>

namespace familyhealth {
constexpr uint32_t SampleRate=25, SamplesPerPacket=25, SamplesPerRecording=90000;
constexpr int64_t SampleMicros=1000000/SampleRate;
constexpr const char* FirmwareVersion="ESP32-MAX30102-0.1.0";
struct Sample { uint32_t red=0,ir=0; };
enum class Quality { Valid,Invalid,Uncertain };
struct Estimate { Quality quality=Quality::Uncertain;bool contact=false;std::optional<int32_t> heartRate,spo2; };
struct Command {
    std::string device,id,assignment,session;bool start=false;int64_t requested=0,expires=0;
    bool operator==(const Command& other) const;
};
bool uuid(const std::string& text);
int64_t parseTime(const std::string& text);
std::string formatTime(int64_t micros);
std::optional<Command> parseCommand(const std::string& payload,const std::string& device,bool retained);
std::vector<uint8_t> encodeSamples(const Sample* samples,size_t count);
using Hash=std::function<std::string(const std::vector<uint8_t>&)>;
std::string statusJson(const std::string& device,const std::string& connection,bool online,int64_t now);
std::string ackJson(const Command& command,bool accepted,int64_t at);
std::string measurementJson(const std::string& device,const std::string& assignment,const std::string& session,const std::string& message,uint64_t sequence,int64_t at,const Estimate& estimate);
std::string rawJson(const std::string& device,const std::string& session,const std::string& recording,uint64_t sequence,uint64_t offset,int64_t first,const Sample* samples,size_t count,bool final,const Hash& hash);

class SignalWindow {
    std::array<uint32_t,100> red_{},ir_{};size_t size_=0;uint32_t minimum_;bool contact_=false,clipped_=false;
public:
    explicit SignalWindow(uint32_t minimum):minimum_(minimum) {}
    void reset();void push(Sample sample);Estimate estimate();
};

enum class Phase { Idle,Starting,Running,Stopping,StopAck };
struct Decision { std::string reply;bool stopSensor=false,reconcile=false,newStart=false; };
class Control {
    struct Cached { Command command;std::string reply; };
    std::array<std::optional<Cached>,16> cache_{};size_t next_=0;
    Phase phase_=Phase::Idle;std::optional<Command> start_,stop_;int startMessage_=-1,stopMessage_=-1;
    std::string remember(const Command& command,bool accepted,int64_t at);
public:
    Phase phase() const { return phase_; }
    const std::optional<Command>& active() const { return start_; }
    const std::optional<Command>& stopping() const { return stop_; }
    Decision command(const Command& command,int64_t now,bool sensorReady);
    void ackQueued(int message,bool newStart);
    bool published(int message,int64_t now);
    std::string stopped(int64_t now);
    void stopAckQueued(int message) { stopMessage_=message;phase_=Phase::StopAck; }
    void disconnected();
};
}
