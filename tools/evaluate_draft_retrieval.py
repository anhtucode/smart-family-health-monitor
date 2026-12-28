"""Offline retrieval-only benchmark on local drafts. No generation or database access."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

from local_ollama import api
from prepare_knowledge_drafts import FOLDER, ROOT

BASICS = "spo2-pulse-basics-vi.txt"
SENSOR = "max30102-overview-vi.txt"
PPG = "ppg-principles-vi.txt"
PROCESS = "measurement-process-vi.txt"
CASES = [
    ("SpO2 và PR trên máy đo có nghĩa là gì?", BASICS),
    ("Sắc tố và độ dày của da có ảnh hưởng kết quả đo không?", BASICS),
    ("MAX30102 giao tiếp với bộ xử lý qua giao diện nào?", SENSOR),
    ("Mô-đun MAX30102 có những đèn LED nào?", SENSOR),
    ("Nguyên lý của phương pháp quang thể tích PPG là gì?", PPG),
    ("Hai thành phần AC và DC trên dạng sóng PPG khác nhau thế nào?", PPG),
    ("Cần chuẩn bị bàn tay thế nào trước khi dùng máy đo kẹp ngón tay?", PROCESS),
    ("Khi nào nên ghi lại kết quả và thời điểm đo khi dùng máy kẹp ngón tay?", PROCESS),
    ("Khi đo SpO2, đặc điểm da có thể làm sai lệch số đo không?", BASICS),
    ("Có thể cấu hình dòng LED trên cảm biến MAX30102 không?", SENSOR),
    ("Tín hiệu quang thể tích thay đổi theo thể tích máu như thế nào?", PPG),
    ("Ngón tay có sơn móng cần chuẩn bị thế nào khi dùng máy kẹp đo SpO2?", PROCESS),
    ("Cách đổi mật khẩu tài khoản gia đình?", None),
    ("Viết chương trình sắp xếp mảng bằng Python.", None),
    ("Làm thế nào để cấu hình chứng chỉ MQTT cho ESP32?", None),
    ("Chỉ số huyết áp được tính bằng công thức nào?", None),
]
DIM = 768
DEFAULT = 0.55


def unit(v):
    if len(v) != DIM or not all(math.isfinite(x) for x in v):
        raise ValueError("Invalid embedding")
    length = math.hypot(*v)
    if not length or not math.isfinite(length):
        raise ValueError("Invalid norm")
    return [x / length for x in v]


def embed(alias, texts):
    if not 1 <= len(texts) <= 16:
        raise ValueError("Unexpected batch size")
    data = api("/api/embed", {"model": alias, "input": texts, "dimensions": DIM, "truncate": False}, timeout=90)
    if len(data["embeddings"]) != len(texts):
        raise ValueError("Missing vectors")
    return [unit(v) for v in data["embeddings"]]


def score(query, expected, vector, corpus):
    ranked = sorted(((math.fsum(a*b for a, b in zip(vector, doc)), name)
                     for name, doc in corpus.items()), reverse=True)
    hits = [name for value, name in ranked[:5] if value >= DEFAULT]
    return {"query":query, "expected":expected, "top_document":ranked[0][1],
            "top_score":round(ranked[0][0], 6), "eligible":hits,
            "first_matches":ranked[0][1] == expected if expected else None,
            "expected_retrieved":expected in hits if expected else None,
            "rejected":not hits}


def main():
    subprocess.run([sys.executable, str(ROOT / "tools/prepare_knowledge_drafts.py"), "--check"], check=True)
    runtime = json.loads((ROOT / "output/local-runtime-verification.json").read_text(encoding="utf-8"))
    model = next(m for m in runtime["models"] if m["source_model"] == "embeddinggemma:300m")
    alias = model["local_alias"]
    digest = model["manifest_sha256"]
    if not any(m["name"] == alias and m["digest"].removeprefix("sha256:") == digest
               for m in api("/api/tags")["models"]):
        raise RuntimeError("Local embedding model does not match runtime evidence")
    manifest = json.loads((FOLDER / "manifest.json").read_text(encoding="utf-8"))
    docs = {}
    hashes = {}
    for doc in manifest["documents"]:
        name = doc["file"]
        raw = (FOLDER / name).read_bytes()
        hashes[name] = hashlib.sha256(raw).hexdigest()
        content = raw.decode("utf-8").replace("\r\n","\n").replace("\r","\n").strip()
        if hashes[name] != doc["sha256"] or not 1 <= len(content) <= 1000:
            raise ValueError("Expected a single verified TXT chunk per document")
        docs[name] = content
    if {name for _, name in CASES if name} != set(docs):
        raise ValueError("Benchmark should cover all drafts")
    vectors = dict(zip(docs, embed(alias, list(docs.values()))))
    queries = embed(alias, [q for q, _ in CASES])
    rows = [score(q, name, v, vectors) for (q, name), v in zip(CASES, queries)]
    positive = [r for r in rows if r["expected"]]
    negative = [r for r in rows if not r["expected"]]
    counts = {"in_scope":len(positive), "ranked_first_before_threshold":sum(r["first_matches"] for r in positive),
              "expected_in_results":sum(r["expected_retrieved"] for r in positive),
              "out_of_scope":len(negative), "out_of_scope_rejected":sum(r["rejected"] for r in negative)}
    report = {"generated_at":datetime.now(timezone.utc).isoformat(), "model_sha256":digest,
              "script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "document_sha256":hashes, "dimensions":DIM, "minimum_cosine":DEFAULT,
              "scope":"In-memory retrieval on unpublished draft text only", "counts":counts, "cases":rows,
              "production_index_used":False, "documents_published":False, "medical_quality_verified":False}
    (ROOT / "output/draft-retrieval.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(counts)


if __name__ == "__main__":
    main()
