"""Load only the two model versions used in the Windows integration tests."""
import json
import os
import sys
import time
import urllib.request

MODELS = (
    ("qwen3:1.7b", "chat", "8f68893c685c3ddff2aa3fffce2aa60a30bb2da65ca488b61fff134a4d1730e7"),
    ("embeddinggemma:300m", "embedding", "85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1"),
)
client = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(path, payload=None):
    data = json.dumps(payload).encode() if payload else None
    req = urllib.request.Request("http://127.0.0.1:11434/api/" + path, data,
                                 {"Content-Type": "application/json"})
    with client.open(req, timeout=1800 if path == "pull" else 10) as response:
        return json.loads(response.read() or b"{}")


def tags():
    return {m["name"]: m["digest"].removeprefix("sha256:") for m in api("tags")["models"]}


def prepare(readonly=False):
    for attempt in range(60):
        try:
            current = tags()
            break
        except OSError:
            if attempt == 59 or readonly:
                raise
            time.sleep(2)
    for source, kind, digest in MODELS:
        alias = "family-health-" + kind + ":" + digest[:16]
        if os.getenv("AI_" + kind.upper() + "_MODEL", alias) != alias:
            raise RuntimeError("Unexpected model alias for " + source)
        if kind == "embedding":
            model_id = "ollama:" + source + "@sha256:" + digest
            if os.getenv("AI_EMBEDDING_MODEL_ID", model_id) != model_id:
                raise RuntimeError("Embedding model ID mismatch")
        if alias not in current and not readonly:
            if source not in current:
                api("pull", {"model": source, "stream": False})
            if tags().get(source) != digest:
                raise RuntimeError("Upstream digest changed for " + source)
            api("copy", {"source": source, "destination": alias})
            current = tags()
        if current.get(alias) != digest:
            raise RuntimeError("Missing or mismatched model " + alias)
        print("Verified", alias, flush=True)


if __name__ == "__main__":
    check = sys.argv[1:] == ["--check"]
    prepare(check)
    if not check:
        os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "--factory",
                 "assistant.app:create_app", "--host", "127.0.0.1", "--port", "8090", "--no-access-log"])
