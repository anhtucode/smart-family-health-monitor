import asyncio
import json
import ssl
import httpx
from fastapi import HTTPException


class JsonTransport:
    """Static configured origins, verified TLS, no proxy inheritance or redirects."""
    def __init__(self, ca_file=None, transport=None):
        context = ssl.create_default_context(cafile=ca_file)
        self.client = httpx.AsyncClient(verify=context, trust_env=False,
                                      follow_redirects=False, transport=transport,
                                      timeout=httpx.Timeout(8.0, connect=3.0))

    async def close(self):
        await self.client.aclose()

    async def request(self, method, url, *, headers=None, body=None, seconds=8, max_bytes=65536):
        try:
            async with asyncio.timeout(seconds):
                async with self.client.stream(method, url, headers=headers, json=body,
                                              timeout=httpx.Timeout(seconds, connect=min(3.0, seconds))) as response:
                    if response.status_code in {401, 403}:
                        raise HTTPException(response.status_code, "Quyền hoặc phiên truy cập không còn hiệu lực.")
                    if response.status_code == 409:
                        raise HTTPException(409, "Nguồn hoặc trạng thái xử lý không còn hiệu lực.")
                    if response.status_code != 200:
                        raise HTTPException(503, "Dịch vụ phụ thuộc chưa sẵn sàng.")
                    data = bytearray()
                    async for part in response.aiter_bytes():
                        if len(data) + len(part) > max_bytes:
                            raise HTTPException(502, "Phản hồi vượt giới hạn.")
                        data.extend(part)
                    return json.loads(data)
        except (httpx.HTTPError, TimeoutError, ValueError) as exc:
            raise HTTPException(503, "Không đọc được phản hồi dịch vụ.") from exc
