from fastapi import HTTPException
from .models import ToolCall


class HealthToolClient:
    def __init__(self, settings, transport):
        self.settings, self.transport = settings, transport

    async def authenticate(self, authorization):
        return await self.transport.request("GET", self.settings.backend_origin.rstrip("/") + "/api/auth/me",
                                            headers={"Authorization": authorization})

    async def authorize_profiles(self, authorization, profiles):
        for profile in sorted(set(profiles)):
            access = await self.transport.request("GET", self.settings.backend_origin.rstrip("/") +
                f"/api/profiles/{profile}/permissions", headers={"Authorization": authorization})
            if access.get("VIEW_HEALTH") is not True:
                raise HTTPException(403, "Không còn quyền xem hồ sơ đã chọn.")

    async def execute(self, authorization, call: ToolCall):
        # Name is a Literal, not a model-provided URL. The bearer never enters model context.
        return await self.transport.request("POST", self.settings.backend_origin.rstrip("/") + "/api/ai/tools/" + call.name,
            headers={"Authorization": authorization},
            body=call.arguments.model_dump(mode="json", by_alias=True, exclude_none=True))

    async def knowledge_search(self, authorization, model_id, dimensions, vector):
        return await self.transport.request("POST", self.settings.backend_origin.rstrip("/") + "/api/knowledge/search",
            headers={"Authorization": authorization}, body={"model_id": model_id, "dimensions": dimensions,
                                                            "embedding": vector, "limit": 5})

    async def check_sources(self, authorization, sources):
        return await self.transport.request("POST", self.settings.backend_origin.rstrip("/") + "/api/knowledge/sources/check",
            headers={"Authorization": authorization}, body={"chunk_ids": [str(s) for s in sources]})
