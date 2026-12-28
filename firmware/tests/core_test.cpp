#include "device_core.hpp"
#include "cJSON.h"
#include <cmath>
#include <fstream>
#include <iostream>
#include <stdexcept>
using namespace familyhealth;
const std::string Device="11111111-1111-4111-8111-111111111111",Assignment="22222222-2222-4222-8222-222222222222",Session="33333333-3333-4333-8333-333333333333",Id="44444444-4444-4444-8444-444444444444";
int count=0;
void check(bool condition,const char* name) { if(!condition)throw std::runtime_error(name);++count; }
template<class F> bool throws(F f) { try{f();return false;}catch(const std::exception&){return true;} }
std::string commandJson(const std::string& suffix="") { return "{\"schema_version\":1,\"device_id\":\""+Device+"\",\"command_id\":\""+Id+"\",\"assignment_id\":\""+Assignment+"\",\"session_id\":\""+Session+"\",\"type\":\"START\",\"requested_at\":\"2026-12-11T01:00:00.000001Z\",\"expires_at\":\"2026-12-11T01:00:15.000001Z\""+suffix+"}"; }
int main(int argc,char** argv) {
try {
    check(uuid(Device)&&!uuid("11111111-1111-4111-8111-11111111111z"),"UUID validation");
    auto now=parseTime("2026-12-11T01:00:00.000001Z");
    check(formatTime(now)=="2026-12-11T01:00:00.000001Z","microsecond roundtrip");
    check(parseTime("2026-12-11T08:00:00.000001123+07:00")==now,"UTC offset and nanosecond truncation");
    check(parseTime("2024-02-29T00:00:00Z")>0&&throws([]{parseTime("2025-02-29T00:00:00Z");}),"leap date");
    check(throws([]{parseTime("2026-12-11T01:00:00");})&&throws([]{parseTime("2026-12-11T01:00:00+14:01");}),"timestamp requires valid timezone");
    auto parsed=parseCommand(commandJson(),Device,false);check(parsed.has_value(),"backend command schema");auto start=*parsed;
    check(!parseCommand(commandJson(),Device,true)&&!parseCommand(commandJson(),Id,false),"retained and foreign commands refused");
    check(!parseCommand(commandJson(",\"type\":\"STOP\""),Device,false)&&!parseCommand(commandJson(",\"unexpected\":0"),Device,false),"duplicate and unknown keys refused");
    check(!parseCommand(commandJson()+"garbage",Device,false)&&!parseCommand(std::string(2049,'x'),Device,false),"trailing data and size limits");
    auto nul=commandJson();nul.insert(10,1,'\0');check(!parseCommand(nul,Device,false),"embedded NUL refused");
    auto escapedNul=commandJson();escapedNul.insert(escapedNul.find(Device)+Device.size(),"\\u0000hidden");check(!parseCommand(escapedNul,Device,false),"JSON escaped NUL cannot truncate device identity");
    Control c;check(!c.command(start,start.expires,true).newStart&&c.phase()==Phase::Idle,"expired command cannot start");
    check(!c.command(start,now-5000001,true).newStart,"future request beyond clock skew ignored");
    auto first=c.command(start,now-1000000,true);check(first.newStart&&c.phase()==Phase::Starting&&!first.reply.empty(),"START accepted awaiting PUBACK");
    auto reply=cJSON_Parse(first.reply.c_str());check(parseTime(cJSON_GetObjectItem(reply,"occurred_at")->valuestring)==now,"ACK clamped to Backend request");cJSON_Delete(reply);
    c.ackQueued(41,first.newStart);check(!c.published(40,now)&&c.published(41,now)&&c.phase()==Phase::Running,"sensor starts only after matching PUBACK");
    auto duplicate=c.command(start,now+20000000,true);check(duplicate.reply==first.reply&&!duplicate.newStart,"QoS1 retries preserve ACK without restarting");
    auto conflict=start;conflict.session=Id;check(c.command(conflict,now,true).reply.empty(),"conflicting reuse of command ID ignored");
    auto other=start;other.id=Session;check(c.command(other,now,true).reconcile,"busy START requests transport reconciliation");
    auto stop=start;stop.id="55555555-5555-4555-8555-555555555555";stop.start=false;
    auto wrong=stop;wrong.session=Id;check(!c.command(wrong,now,true).stopSensor,"foreign session cannot stop capture");
    stop.id="66666666-6666-4666-8666-666666666666";auto decision=c.command(stop,now,true);check(decision.stopSensor&&decision.reply.empty()&&c.phase()==Phase::Stopping,"STOP awaits sensor/raw drain");
    check(c.command(stop,now,true).reply.empty(),"pending STOP retry does not acknowledge early");
    auto stopped=c.stopped(now+2000000);check(!stopped.empty(),"STOP ACK after drain");c.stopAckQueued(50);c.published(50,now+2000000);check(c.phase()==Phase::Idle&&!c.active(),"STOP PUBACK clears active context");
    check(c.command(stop,now+20000000,true).reply==stopped,"duplicate STOP preserves original response");
    c.disconnected();check(c.phase()==Phase::Idle&&c.command(start,start.expires,true).reply.empty(),"disconnect drops command cache and active session");
    Control late;auto accepted=late.command(start,now,true);late.ackQueued(7,accepted.newStart);check(!late.published(7,start.expires)&&late.phase()==Phase::Starting,"late PUBACK cannot start samples");
    Control notReady;check(!notReady.command(start,now,false).newStart&&notReady.phase()==Phase::Idle,"missing sensor refuses START");
    Sample samples[]={{0x010203,0x020304},{0,0x03ffff}};
    auto bytes=encodeSamples(samples,2);check(bytes==std::vector<uint8_t>({0,1,2,3,0,2,3,4,0,0,0,0,0,3,255,255}),"raw RED then IR unsigned big endian");
    check(throws([&]{Sample invalid{0x40000,0};encodeSamples(&invalid,1);})&&throws([&]{encodeSamples(samples,0);}),"raw rejects ADC overflow and empty chunk");
    Estimate invalid{Quality::Valid,false,75,98};auto m=cJSON_Parse(measurementJson(Device,Assignment,Session,Id,0,now,invalid).c_str());
    check(cJSON_IsNull(cJSON_GetObjectItem(m,"heart_rate"))&&std::string(cJSON_GetObjectItem(m,"quality")->valuestring)!="VALID","lost contact never publishes valid metrics");cJSON_Delete(m);
    SignalWindow signal(50000);signal.push({70000,0});check(signal.estimate().quality==Quality::Invalid&&!signal.estimate().contact,"lost-contact window reset");
    signal.push({70000,90000});check(signal.estimate().quality==Quality::Uncertain&&!signal.estimate().spo2,"warm-up withholds metrics");
    signal.push({0x3ffff,90000});check(signal.estimate().quality==Quality::Invalid,"clipped ADC invalidates quality");
    signal.reset();for(int i=0;i<100;i++)signal.push({uint32_t(70000+4000*std::sin(i*2*3.141592653589793/20)),uint32_t(90000+7000*std::sin(i*2*3.141592653589793/20))});auto estimate=signal.estimate();
    check(estimate.contact&&(estimate.quality!=Quality::Valid||(estimate.heartRate&&estimate.spo2&&*estimate.heartRate>0&&*estimate.spo2>=0&&*estimate.spo2<=100)),"reference algorithm finite output on synthetic signal");
    signal.push({70000,10});check(!signal.estimate().heartRate,"contact loss discards previous numeric result");
    if(argc>1) {
        std::ofstream fixture(argv[1]);fixture<<"{\"command\":"<<commandJson()<<",\"ack\":"<<first.reply<<",\"measurement\":"<<measurementJson(Device,Assignment,Session,Id,0,now+40000,{Quality::Valid,true,75,98})<<",\"raw\":"<<rawJson(Device,Session,Id,0,0,now+40000,samples,2,true,[](const std::vector<uint8_t>&){return "6d66092aa05c858532b4204b520aa46592daabbd57f34a294d22ecb43cea0455";})<<",\"offline\":"<<statusJson(Device,Id,false,0)<<"}";
    }
    std::cout<<"PASS "<<count<<" firmware core assertions\n";return 0;
} catch(const std::exception& e) { std::cerr<<"FAIL: "<<e.what()<<"\n";return 1; }
}
