import re
import unicodedata

from fastapi import HTTPException
from .models import Answer
from .health_narration import GroundedHealthNarrator


# Some classifiers keep the numerical task and drop a second, explicit
# request for a sourced explanation. This rule never creates a health call.
_DOCUMENT_CLAUSE = re.compile(
    r"(?:[.!?;\n]\s*|\b(?:và|rồi|đồng thời|ngoài ra|sau đó|kèm theo)\s+)"
    r"(?:hãy\s+|vui lòng\s+)?"
    r"(?:giải thích|trình bày|cho biết|trả lời|giải đáp)\s+"
    r"(?:(?:dựa\s+)?(?:theo|trên|vào)\s+)?"
    r"(?:các\s+)?(?:tài liệu|nguồn tham khảo|nguồn đã duyệt|hướng dẫn đã duyệt)\b"
    r"\s*[:,–-]?\s*(?P<topic>.+)", re.IGNORECASE | re.DOTALL)


def document_topic(text):
    match = _DOCUMENT_CLAUSE.search(unicodedata.normalize('NFC', text))
    if not match:
        return None
    topic = match['topic'].strip()
    return topic if any(c.isalpha() for c in topic) else None


def number(value):
    if value is None:
        return "không có dữ liệu hợp lệ"
    return f"{float(value):.2f}".rstrip("0").rstrip(".")


def summary(data):
    state = data.get("data_state")
    if state != "AVAILABLE":
        return "Không có số đo hợp lệ trong khoảng đã chọn (" + str(state) + ")."
    return (f"Từ {data['from']} đến trước {data['to']}: {data['valid_count']}/{data['observed_count']} mẫu hợp lệ. "
            f"Nhịp tim trung bình {number(data['heart_rate_avg'])} bpm; SpO₂ trung bình {number(data['spo2_avg'])}%. "
            "Đây là trung bình theo mẫu quan sát, không đại diện cho thời gian chưa đo.")


def describe(tool, data):
    if tool == "getHealthStatistics":
        return summary(data)
    if tool == "compareHealthPeriods":
        if not data["comparable"]:
            return "Chưa đủ số đo hợp lệ ở cả hai giai đoạn để so sánh.\nA: " + summary(data["period_a"]) + "\nB: " + summary(data["period_b"])
        d = data["delta_b_minus_a"]
        return ("A: " + summary(data["period_a"]) + "\nB: " + summary(data["period_b"]) +
                f"\nChênh lệch B − A: nhịp tim {number(d['heart_rate_avg'])} bpm, SpO₂ {number(d['spo2_avg'])} điểm phần trăm. Không suy ra tình trạng bệnh.")
    if tool == "getLatestHealthData":
        if data["data_state"] != "CURRENT" or not data.get("measurement"):
            return f"Hiện chưa có số đo trực tiếp hợp lệ; trạng thái: {data['data_state']}."
        m = data["measurement"]
        return f"Lúc {m['measured_at']}: nhịp tim {number(m['heart_rate'])} bpm, SpO₂ {number(m['spo2'])}%."
    items = data["items"]
    suffix = " Danh sách đã bị cắt; không dùng để tính trung bình hoặc tổng toàn kỳ." if data["has_more"] else ""
    if tool == "getAlertHistory":
        lines = [f"{r['triggered_at']}: {r['event_type']} — {r['lifecycle_state']}" for r in items]
        return ("Không có cảnh báo trong khoảng đã chọn." if not items else "Cảnh báo trong khoảng đã chọn:\n" + "\n".join(lines)) + suffix
    lines = []
    for r in items:
        valid = r["quality"] == "VALID" and r["contact_detected"]
        lines.append(f"{r['measured_at']}: " +
                     (f"{number(r['heart_rate'])} bpm; SpO₂ {number(r['spo2'])}%" if valid else "mẫu không hợp lệ/không tiếp xúc, không diễn giải giá trị."))
    return ("Không có số đo trong khoảng đã chọn." if not items else "Số đo gần nhất trong khoảng đã chọn:\n" + "\n".join(lines)) + suffix


class AIOrchestrator:
    def __init__(self, provider, tools, rag):
        self.provider, self.tools, self.rag = provider, tools, rag
        self.health_narrator=GroundedHealthNarrator(provider)

    async def answer(self, question, authorization):
        await self.tools.authenticate(authorization)  # Before disclosing even the question to a model.
        await self.tools.authorize_profiles(authorization, question.profile_ids)
        plan = await self.provider.plan(question)
        scope = set(question.profile_ids)
        # Validate the entire plan before the first tool, including otherwise valid earlier calls.
        if any(c.arguments.profileId not in scope for c in plan.calls):
            raise HTTPException(403, "AI chọn hồ sơ ngoài phạm vi người dùng đã chọn.")
        if plan.needs_clarification or not plan.calls and not plan.knowledge_requested:
            return Answer(answer="Hãy chọn rõ hồ sơ và khoảng thời gian cần xem. Ví dụ: thống kê hồ sơ đã chọn trong 7 ngày qua.",
                          status="NEEDS_CLARIFICATION", referenced_profile_ids=[])
        outputs, references, seen, executed = [], set(), set(), []
        for call in plan.calls:
            signature = call.model_dump_json()
            if signature in seen:
                continue
            seen.add(signature)
            result = await self.tools.execute(authorization, call)
            if result.get("tool") != call.name or str(result.get("profile_id")) != str(call.arguments.profileId):
                raise HTTPException(502, "Tool trả về sai ngữ cảnh.")
            references.add(call.arguments.profileId)
            executed.append((call,result))
            outputs.append(f"Hồ sơ {call.arguments.profileId}:\n" + describe(call.name, result["data"]))
        if executed:
            await self.tools.authenticate(authorization)
            await self.tools.authorize_profiles(authorization,references)
            outputs.append('Diễn giải:\n'+await self.health_narrator.answer(question.question,executed))
        sources = []
        topic = document_topic(question.question) if executed else None
        needs_knowledge = plan.knowledge_requested or topic is not None
        if needs_knowledge:
            # Keep dates, identifiers and metrics from the first clause out of
            # retrieval when the user provided a separate document question.
            query = question.model_copy(update={'question': topic, 'history': [], 'profile_ids': []}) if topic else question
            text, sources = await self.rag.answer(query, authorization)
            outputs.append(text)
        # Exact health values stay Backend-computed; model health prose cannot replace that fact block.
        answer = "\n\n".join(outputs)
        if len(answer) > 24000:
            raise HTTPException(502, "Kết quả quá dài; hãy thu hẹp truy vấn.")
        await self.tools.authenticate(authorization)
        await self.tools.authorize_profiles(authorization, references)
        return Answer(answer=answer, status="KNOWLEDGE_UNAVAILABLE" if needs_knowledge and not sources else "COMPLETED",
                      referenced_profile_ids=sorted(references), source_chunk_ids=sources)
