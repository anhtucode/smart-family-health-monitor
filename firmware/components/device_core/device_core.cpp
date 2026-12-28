#include "device_core.hpp"
#include "cJSON.h"
#include "reference.hpp"
#include <algorithm>
#include <cctype>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <memory>
#include <stdexcept>

namespace familyhealth {
namespace {
using Json=std::unique_ptr<cJSON,decltype(&cJSON_Delete)>;
Json object() { auto p=cJSON_CreateObject();if(!p) throw std::bad_alloc();return Json(p,cJSON_Delete); }
void text(cJSON* p,const char* key,const std::string& v) { if(!cJSON_AddStringToObject(p,key,v.c_str())) throw std::bad_alloc(); }
void number(cJSON* p,const char* key,double v) { if(!cJSON_AddNumberToObject(p,key,v)) throw std::bad_alloc(); }
void boolean(cJSON* p,const char* key,bool v) { if(!cJSON_AddBoolToObject(p,key,v)) throw std::bad_alloc(); }
std::string print(Json p) { char* bytes=cJSON_PrintUnformatted(p.get());if(!bytes) throw std::bad_alloc();std::string result(bytes);cJSON_free(bytes);return result; }
Json base(const std::string& device) { if(!uuid(device)) throw std::invalid_argument("Invalid device UUID");auto p=object();number(p.get(),"schema_version",1);text(p.get(),"device_id",device);return p; }
std::string string(cJSON* p,const char* key) { auto v=cJSON_GetObjectItemCaseSensitive(p,key);if(!cJSON_IsString(v) || !v->valuestring) throw std::invalid_argument("String required");return v->valuestring; }
int digits(const std::string& s,size_t at,size_t count) { if(at+count>s.size()) throw std::invalid_argument("Invalid timestamp");int n=0;for(size_t i=at;i<at+count;i++) { if(s[i]<'0'||s[i]>'9') throw std::invalid_argument("Invalid timestamp");n=n*10+s[i]-'0'; }return n; }
int64_t days(int y,unsigned m,unsigned d) { y-=m<=2;const int era=(y>=0?y:y-399)/400;const unsigned yo=y-era*400,dy=(153*(m+(m>2?-3:9))+2)/5+d-1;return static_cast<int64_t>(era)*146097+yo*365+yo/4-yo/100+dy-719468; }
}
bool uuid(const std::string& s) {
    if(s.size()!=36) return false;
    for(size_t i=0;i<s.size();i++) if(i==8||i==13||i==18||i==23) { if(s[i]!='-') return false; } else if(!std::isxdigit(static_cast<unsigned char>(s[i]))) return false;
    return true;
}
int64_t parseTime(const std::string& s) {
    if(s.size()<20 || s[4]!='-'||s[7]!='-'||s[10]!='T'||s[13]!=':'||s[16]!=':') throw std::invalid_argument("Invalid timestamp");
    int y=digits(s,0,4),m=digits(s,5,2),d=digits(s,8,2),h=digits(s,11,2),mi=digits(s,14,2),sec=digits(s,17,2);
    const int monthDays[]={31,28,31,30,31,30,31,31,30,31,30,31};bool leap=y%4==0&&(y%100!=0||y%400==0);
    if(y<1970||y>2100||m<1||m>12||d<1||d>monthDays[m-1]+(m==2&&leap)||h>23||mi>59||sec>59) throw std::invalid_argument("Invalid timestamp");
    size_t pos=19;int micros=0;
    if(pos<s.size()&&s[pos]=='.') { pos++;size_t begin=pos;while(pos<s.size()&&std::isdigit(static_cast<unsigned char>(s[pos]))) pos++;size_t n=pos-begin;if(n<1||n>9) throw std::invalid_argument("Invalid fraction");for(size_t i=0;i<6;i++) micros=micros*10+(i<n?s[begin+i]-'0':0); }
    int offset=0;
    if(pos+1==s.size()&&s[pos]=='Z') {}
    else if(pos+6==s.size()&&(s[pos]=='+'||s[pos]=='-')&&s[pos+3]==':') { int hours=digits(s,pos+1,2),minutes=digits(s,pos+4,2);if(hours>14||minutes>59||(hours==14&&minutes!=0)) throw std::invalid_argument("Invalid offset");offset=(hours*60+minutes)*60*(s[pos]=='+'?1:-1); }
    else throw std::invalid_argument("Timezone required");
    return ((days(y,m,d)*24+h)*3600+mi*60+sec-offset)*1000000+micros;
}
std::string formatTime(int64_t micros) {
    if(micros<0||micros>=days(2101,1,1)*86400000000LL) { throw std::invalid_argument("Invalid time"); }
    time_t seconds=static_cast<time_t>(micros/1000000);std::tm t{};
#ifdef _WIN32
    if(gmtime_s(&t,&seconds)!=0) throw std::invalid_argument("UTC conversion failed");
#else
    if(!gmtime_r(&seconds,&t)) throw std::invalid_argument("UTC conversion failed");
#endif
    char date[24],fraction[9];
    if(std::strftime(date,sizeof(date),"%Y-%m-%dT%H:%M:%S",&t)!=19) throw std::invalid_argument("UTC formatting failed");
    std::snprintf(fraction,sizeof(fraction),".%06dZ",static_cast<int>(micros%1000000));
    return std::string(date)+fraction;
}
bool Command::operator==(const Command& b) const { return device==b.device&&id==b.id&&assignment==b.assignment&&session==b.session&&start==b.start&&requested==b.requested&&expires==b.expires; }
std::optional<Command> parseCommand(const std::string& payload,const std::string& device,bool retained) {
    if(retained||payload.empty()||payload.size()>2048||payload.find('\0')!=std::string::npos||payload.find("\\u0000")!=std::string::npos) return {};
    try {
        Json p(cJSON_ParseWithLengthOpts(payload.c_str(),payload.size()+1,nullptr,1),cJSON_Delete);if(!p||!cJSON_IsObject(p.get())) return {};
        const char* keys[]={"schema_version","device_id","command_id","assignment_id","session_id","type","requested_at","expires_at"};unsigned mask=0;
        for(auto item=p->child;item;item=item->next) { unsigned bit=0;for(unsigned i=0;i<8;i++) if(item->string&&std::string(item->string)==keys[i]) bit=1u<<i;if(!bit||(mask&bit)) return {};mask|=bit; }
        auto version=cJSON_GetObjectItemCaseSensitive(p.get(),"schema_version");if(mask!=255||!cJSON_IsNumber(version)||version->valuedouble!=1) return {};
        Command c;c.device=string(p.get(),"device_id");c.id=string(p.get(),"command_id");c.assignment=string(p.get(),"assignment_id");c.session=string(p.get(),"session_id");
        for(auto value:{&c.device,&c.id,&c.assignment,&c.session}) { if(!uuid(*value)) return {};std::transform(value->begin(),value->end(),value->begin(),[](unsigned char v){return std::tolower(v);}); }
        if(c.device!=device) { return {}; }
        auto type=string(p.get(),"type");if(type!="START"&&type!="STOP") return {};c.start=type=="START";
        c.requested=parseTime(string(p.get(),"requested_at"));c.expires=parseTime(string(p.get(),"expires_at"));if(c.expires<=c.requested||c.expires-c.requested>30000000) return {};return c;
    } catch(const std::exception&) { return {}; }
}
std::vector<uint8_t> encodeSamples(const Sample* samples,size_t count) {
    if(!samples||!count||count>4096) { throw std::invalid_argument("Sample count"); }
    std::vector<uint8_t> bytes;bytes.reserve(count*8);
    for(size_t i=0;i<count;i++) {
        for(uint32_t value:{samples[i].red,samples[i].ir}) { if(value>0x3ffff) throw std::invalid_argument("ADC range");for(int shift=24;shift>=0;shift-=8) bytes.push_back(static_cast<uint8_t>(value>>shift)); }
    }
    return bytes;
}
std::string statusJson(const std::string& device,const std::string& connection,bool online,int64_t now) { auto p=base(device);text(p.get(),"connection_id",connection);text(p.get(),"connection_state",online?"ONLINE":"OFFLINE");if(online) text(p.get(),"occurred_at",formatTime(now));else cJSON_AddNullToObject(p.get(),"occurred_at");text(p.get(),"firmware_version",FirmwareVersion);return print(std::move(p)); }
std::string ackJson(const Command& c,bool accepted,int64_t at) { auto p=base(c.device);text(p.get(),"command_id",c.id);text(p.get(),"assignment_id",c.assignment);text(p.get(),"session_id",c.session);boolean(p.get(),"accepted",accepted);text(p.get(),"occurred_at",formatTime(at));return print(std::move(p)); }
std::string measurementJson(const std::string& device,const std::string& assignment,const std::string& session,const std::string& message,uint64_t sequence,int64_t at,const Estimate& e) {
    auto p=base(device);text(p.get(),"assignment_id",assignment);text(p.get(),"session_id",session);text(p.get(),"message_id",message);number(p.get(),"sequence_no",sequence);text(p.get(),"measured_at",formatTime(at));
    bool valid=e.quality==Quality::Valid&&e.contact&&e.heartRate&&e.spo2&&*e.heartRate>0&&*e.spo2>=0&&*e.spo2<=100;
    if(valid) { number(p.get(),"heart_rate",*e.heartRate);number(p.get(),"spo2",*e.spo2); } else { cJSON_AddNullToObject(p.get(),"heart_rate");cJSON_AddNullToObject(p.get(),"spo2"); }
    text(p.get(),"quality",valid?"VALID":e.quality==Quality::Invalid?"INVALID":"UNCERTAIN");boolean(p.get(),"contact_detected",e.contact);return print(std::move(p));
}
std::string rawJson(const std::string& device,const std::string& session,const std::string& recording,uint64_t sequence,uint64_t offset,int64_t first,const Sample* samples,size_t count,bool final,const Hash& hash) {
    auto bytes=encodeSamples(samples,count);auto p=base(device);text(p.get(),"session_id",session);text(p.get(),"recording_id",recording);number(p.get(),"chunk_sequence",sequence);number(p.get(),"sample_rate_hz",SampleRate);number(p.get(),"start_sample_offset",offset);text(p.get(),"measured_start_at",formatTime(first));number(p.get(),"sample_count",count);
    auto list=cJSON_AddArrayToObject(p.get(),"samples");if(!list) throw std::bad_alloc();for(size_t i=0;i<count;i++) { auto s=cJSON_CreateObject();if(!s) throw std::bad_alloc();cJSON_AddItemToArray(list,s);number(s,"red",samples[i].red);number(s,"ir",samples[i].ir); }
    auto digest=hash(bytes);if(digest.size()!=64||digest.find_first_not_of("0123456789abcdef")!=std::string::npos) throw std::invalid_argument("Invalid checksum");text(p.get(),"checksum",digest);boolean(p.get(),"is_final",final);if(final) number(p.get(),"total_sample_count",offset+count);else cJSON_AddNullToObject(p.get(),"total_sample_count");return print(std::move(p));
}
void SignalWindow::reset() { size_=0;contact_=false;clipped_=false; }
void SignalWindow::push(Sample s) {
    contact_=s.ir>=minimum_;clipped_=s.ir>=0x3fff0||s.red>=0x3fff0||s.red==0;
    if(!contact_||clipped_) { size_=0;return; }
    if(size_==100) { std::move(red_.begin()+1,red_.end(),red_.begin());std::move(ir_.begin()+1,ir_.end(),ir_.begin());size_=99; }
    red_[size_]=s.red;ir_[size_]=s.ir;size_++;
}
Estimate SignalWindow::estimate() {
    Estimate result;result.contact=contact_;if(!contact_||clipped_) { result.quality=Quality::Invalid;return result; }if(size_<100) return result;
    int32_t spo2=-999,heart=-999;int8_t validSpo2=0,validHeart=0;maxim_heart_rate_and_oxygen_saturation(ir_.data(),100,red_.data(),&spo2,&validSpo2,&heart,&validHeart);
    if(validSpo2&&validHeart&&heart>0&&spo2>=0&&spo2<=100) { result.quality=Quality::Valid;result.heartRate=heart;result.spo2=spo2; }return result;
}
std::string Control::remember(const Command& c,bool accepted,int64_t at) { auto reply=ackJson(c,accepted,at);cache_[next_++%cache_.size()]=Cached{c,reply};return reply; }
Decision Control::command(const Command& c,int64_t now,bool ready) {
    for(auto& previous:cache_) if(previous&&previous->command.id==c.id) { if(previous->command==c) return {previous->reply};return {}; }
    if(c.expires<=now||c.requested>now+5000000||c.expires-now>35000000) return {};
    if(c.start) {
        if(phase_==Phase::Idle&&ready) { start_=c;phase_=Phase::Starting;startMessage_=-1;return {remember(c,true,std::max(now,c.requested)),false,false,true}; }
        return {remember(c,false,std::max(now,c.requested)),false,phase_==Phase::Running,false};
    }
    if(stop_&&stop_->id==c.id&&*stop_==c) return {};
    if(phase_==Phase::Running&&start_&&c.assignment==start_->assignment&&c.session==start_->session) { stop_=c;phase_=Phase::Stopping;return {"",true}; }
    return {remember(c,false,std::max(now,c.requested))};
}
void Control::ackQueued(int message,bool newStart) { if(newStart&&phase_==Phase::Starting) startMessage_=message; }
bool Control::published(int message,int64_t now) {
    if(phase_==Phase::Starting&&startMessage_==message&&start_&&now<start_->expires) { phase_=Phase::Running;return true; }
    if(phase_==Phase::StopAck&&stopMessage_==message) { start_.reset();stop_.reset();phase_=Phase::Idle; }return false;
}
std::string Control::stopped(int64_t now) { if(phase_!=Phase::Stopping||!stop_||now>=stop_->expires) return {};return remember(*stop_,true,std::max(now,stop_->requested)); }
void Control::disconnected() { start_.reset();stop_.reset();phase_=Phase::Idle;startMessage_=stopMessage_=-1;for(auto& v:cache_) v.reset();next_=0; }
}
