"""Give the LLM bounded authorized results while keeping numeric facts in program-rendered text."""
import re
import unicodedata
from fastapi import HTTPException
from pydantic import ValidationError
from .models import HealthNarration

STAT_FIELDS={'data_state','from','to','observed_count','valid_count','excluded_count','invalid_count',
             'uncertain_count','no_contact_count','first_valid_at','last_valid_at','heart_rate_min',
             'heart_rate_max','heart_rate_avg','spo2_min','spo2_max','spo2_avg','aggregation','completeness'}
MEASUREMENT_FIELDS={'measured_at','heart_rate','spo2','quality','contact_detected'}


def subset(value,fields):
    return {key:item for key,item in value.items() if key in fields}


def health_sources(executed):
    sources=[]
    for index,(call,result) in enumerate(executed):
        data=result['data']
        if call.name=='compareHealthPeriods':
            safe={'period_a':subset(data['period_a'],STAT_FIELDS),'period_b':subset(data['period_b'],STAT_FIELDS),
                  'comparable':data['comparable'],'delta_b_minus_a':subset(data.get('delta_b_minus_a',{}),{'heart_rate_avg','spo2_avg'})}
        elif call.name=='getHealthStatistics':safe=subset(data,STAT_FIELDS)
        elif call.name=='getLatestHealthData':
            safe={'data_state':data['data_state'],'measurement':subset(data['measurement'],MEASUREMENT_FIELDS) if data['data_state']=='AVAILABLE' and data.get('measurement') else None}
        else:
            # Never invite the model to compute population statistics from a truncated list.
            safe=subset(data,{'data_state','from','to','has_more','completeness'})
            safe['returned_count']=len(data['items'])
        sources.append({'source_id':'H'+str(index),'profile_id':str(call.arguments.profileId),'tool':call.name,'data':safe})
    return sources


def validate_narration(value,sources):
    try:value=HealthNarration.model_validate(value)
    except ValidationError as error:raise HTTPException(502,'AI diễn đạt sai schema kết quả sức khỏe.') from error
    expected={source['source_id'] for source in sources}
    if set(value.source_ids)!=expected or len(value.source_ids)!=len(expected):
        raise HTTPException(502,'AI diễn đạt tham chiếu sai kết quả sức khỏe.')
    text=unicodedata.normalize('NFKC',value.text).casefold()
    text=re.sub(r'\bspo2\b','oxygen',text)
    number_words=r'\b(một|hai|ba|bốn|tư|năm|sáu|bảy|bẩy|tám|chín|mười|mươi|trăm|nghìn|ngàn|triệu|tỷ|zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand)\b'
    unsupported=('bình thường','bất thường','chẩn đoán','điều trị','thuốc','cấp cứu','nguy hiểm','an toàn','nguy cơ',
                 'mắc bệnh','triệu chứng','cao hơn','thấp hơn','tăng','giảm','ổn định','không thay đổi','nên ','hãy ','cần ','phải ',
                 'http://','https://','www.')
    if not text.strip() or any(ch.isdecimal() for ch in text) or re.search(number_words,text) or any(word in text for word in unsupported):
        raise HTTPException(502,'AI diễn đạt vượt phạm vi mô tả dữ liệu; không sử dụng nội dung đó.')
    return value.text.strip()


class GroundedHealthNarrator:
    def __init__(self,provider):self.provider=provider

    async def answer(self,question,executed):
        sources=health_sources(executed)
        narration=await self.provider.describe_health(question,sources)
        return validate_narration(narration,sources)
