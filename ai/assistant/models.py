from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HistoryMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=12000)


class Question(StrictModel):
    question: str = Field(min_length=1, max_length=4000)
    profile_ids: list[UUID] = Field(max_length=4)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def bounded_context(self):
        if not self.question.strip() or sum(len(m.content) for m in self.history) > 12000:
            raise ValueError("Blank question or oversized history")
        return self


ToolName = Literal["getLatestHealthData", "getHealthHistory", "getHealthStatistics",
                   "compareHealthPeriods", "getAlertHistory"]


class Arguments(StrictModel):
    profileId: UUID = Field(description="Copy an exact UUID from selected_profile_ids. Never invent a UUID or use one outside that list.")
    # Aliases match the Java business-tool contract.
    start: AwareDatetime | None = Field(default=None, alias="from")
    to: AwareDatetime | None = None
    periodBFrom: AwareDatetime | None = None
    periodBTo: AwareDatetime | None = None
    limit: int | None = Field(default=None, ge=1, le=200, strict=True)


class ToolCall(StrictModel):
    name: ToolName = Field(description="getLatestHealthData: latest/current measurements, no dates needed; getHealthHistory: measurement list; getHealthStatistics: average/statistics; compareHealthPeriods: compare two periods; getAlertHistory: alert list")
    arguments: Arguments

    @model_validator(mode="after")
    def validate_range(self):
        a = self.arguments
        if self.name == "getLatestHealthData":
            if any(v is not None for k, v in a.model_dump().items() if k != "profileId"):
                raise ValueError("Latest tool takes only profileId")
            return self
        pairs = [(a.start, a.to)]
        if self.name == "compareHealthPeriods":
            pairs.append((a.periodBFrom, a.periodBTo))
        elif a.periodBFrom is not None or a.periodBTo is not None:
            raise ValueError("Only comparison accepts a second period")
        if a.limit is not None and self.name not in {"getHealthHistory", "getAlertHistory"}:
            raise ValueError("Only history tools accept a limit")
        for start, end in pairs:
            if start is None or end is None or not start < end or end - start > timedelta(days=31):
                raise ValueError("Each period must increase and span at most 31 days")
        return self


class Plan(StrictModel):
    calls: list[ToolCall] = Field(default_factory=list, max_length=5, description="Read-only personal health calls, only for selected profiles. Empty for general knowledge, missing profiles or out-of-scope UUIDs.")
    needs_clarification: bool = Field(default=False, strict=True, description="True when personal data needs a missing profile/period or asks for a non-selected UUID. False for general knowledge even with no profiles selected.")
    knowledge_requested: bool = Field(default=False, strict=True, description="True for general explanations/knowledge requiring approved documents. False for a request that only reads measurements or statistics.")


class Intent(StrictModel):
    mode: Literal["READ_PERSONAL_DATA", "EXPLAIN_KNOWLEDGE", "BOTH"] = Field(description="READ_PERSONAL_DATA includes looking up a person's measurements, calculating averages and comparing their periods, even without values supplied in the question. EXPLAIN_KNOWLEDGE is general explanations without personal-data lookup. BOTH explicitly requests each of these.")


class HealthCalls(StrictModel):
    calls: list[ToolCall] = Field(max_length=5, description="Personal health read calls only. Use exact selected UUIDs and the tool parameters required by the question.")


class HealthNarration(StrictModel):
    text: str = Field(min_length=1, max_length=1600, description="Vietnamese prose about observed-data coverage and validity only. No quantities, dates, source IDs, trends, clinical conclusions or advice; exact values are rendered separately by the application.")
    source_ids: list[str] = Field(min_length=1, max_length=5, description="Every supplied health source ID, once each. No document citations or invented sources.")


class Answer(StrictModel):
    answer: str
    status: Literal["COMPLETED", "NEEDS_CLARIFICATION", "KNOWLEDGE_UNAVAILABLE"]
    referenced_profile_ids: list[UUID]
    source_chunk_ids: list[UUID] = Field(default_factory=list, max_length=5)


class EmbeddingRequest(StrictModel):
    texts: list[str] = Field(min_length=1, max_length=16)
    model_id: str = Field(min_length=1, max_length=200)
    dimensions: int = Field(ge=1, le=4096, strict=True)

    @model_validator(mode="after")
    def bounded_texts(self):
        if any(not t.strip() or len(t) > 4000 for t in self.texts) or sum(map(len, self.texts)) > 16000:
            raise ValueError("Embedding text limit")
        return self


class GroundedClaim(StrictModel):
    text: str = Field(min_length=1, max_length=1500)
    source_ids: list[UUID] = Field(min_length=1, max_length=3)


class GroundedAnswer(StrictModel):
    claims: list[GroundedClaim] = Field(default_factory=list, max_length=5)
