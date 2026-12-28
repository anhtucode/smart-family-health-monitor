"""Native Windows AOT integration with local models, Vietnamese PDF and synthetic accounts."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import uuid

import local_ai as ai
import local_backend as backend
import local_database as db
import local_mqtt as mqtt
import windows_release as win
from windows_evidence import verified_windows
from live_ai_check import user, operator, request, CONFIG
from live_assistant_check import measurements
from live_pdf_rag_check import png_dimensions

PDF = win.OUT / "pdf/kiem-thu-hien-thi.pdf"
APPROVED_FIXTURE_HASH = "9c7b99f191b692ee1d77ae4de67a86b36aedc127c3f8cf3bfa142097f6a9e5b1"
TITLE = "Kiểm thử giao diện giám sát"
PHASES = ["chat","selected","answered","hybrid","reopen","source","paging","withdrawn","revoked","deleted"]


def inputs():
    files = [Path(__file__), win.REPORT, PDF, *(win.WIN / p for p in
            ("native_check.dart","monitor_check.dart","assistant_check.dart")),
            *(win.ROOT / "tools" / p for p in ("live_ai_check.py","live_assistant_check.py",
             "live_pdf_rag_check.py","live_iot_check.py","windows_pdf_fixture.py"))]
    return {p.relative_to(win.ROOT).as_posix():win.digest(p) for p in files}


def upload(token):
    if win.digest(PDF) != APPROVED_FIXTURE_HASH:
        raise RuntimeError("Only the reviewed synthetic QA PDF can be used here")
    boundary = "qa-win-"+uuid.uuid4().hex
    parts = []
    for key,value in (("title",TITLE),("publisher","Smart Family Health"),("version","QA-VI-1")):
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n'
                      'Content-Type: text/plain; charset=UTF-8\r\n\r\n'+value+'\r\n').encode())
    parts += [(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="test-vi.pdf"\r\n'
               'Content-Type: application/pdf\r\n\r\n').encode(),PDF.read_bytes(),f"\r\n--{boundary}--\r\n".encode()]
    response = request("POST","/api/knowledge/documents",token,raw=b"".join(parts),
                       media="multipart/form-data; boundary="+boundary,expected=201)
    return str(uuid.UUID(response["document_id"]))


def main():
    artifact = json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))
    if not (ai.matches_running_source() and backend.health() and mqtt.current()
            and verified_windows(artifact["sha256"]) == (True,True)):
        raise RuntimeError("Start the project services and check the Windows build first")
    fingerprint = inputs()
    model_source = ai.source_fingerprint()
    cfg = db.load()
    work = win.ROOT / ".runtime/local-stack" / ("native-ai-"+uuid.uuid4().hex)
    work.mkdir()
    test = work / "app"
    print("Compiling Windows AOT assistant check",flush=True)
    release = json.loads(win.REPORT.read_text(encoding="utf-8"))
    win.assemble("windows/assistant_check.dart",work / "test")
    shutil.copytree(win.OUT / release["folder"],test)
    shutil.copy2(work / "test/windows/app.so",test / "data/app.so")
    if win.inventory(work / "test/flutter_assets") != win.inventory(test / "data/flutter_assets"):
        raise RuntimeError("Inconsistent Windows Flutter assets")

    def sql(statement):
        return db.sql(cfg,statement,"family_health",app=True)

    def granted():
        return sql(f"""SELECT count(*) FROM profile_access_grants WHERE profile_id='{profile}'
                        AND viewer_user_id='{vid}' AND status='ACTIVE';""") != "0"

    def published():
        return sql(f"SELECT count(*) FROM knowledge_documents WHERE document_id='{doc}' AND effective;") != "0"

    owner = reader = profile = doc = None
    admin = False
    try:
        owner = user()
        reader = user()
        uid,vid = (str(uuid.UUID(account["id"])) for account in [owner,reader])
        token = owner["token"]
        viewer = reader["token"]
        profile = str(uuid.UUID(request("POST","/api/profiles",token,{"fullName":"Hồ sơ AI mô phỏng"},expected=201)["profile_id"]))
        path = "/api/profiles/"+profile
        dev,begin,end = measurements(work,token,path)
        request("PUT",path+"/grants",token,{"viewerEmail":reader["email"],"canViewHealth":True,
                "canReceiveAlert":False,"canManageAlert":False,"canManageProfile":False,"canManageDevice":False})
        print("PASS HTTPS profiles and four valid MQTT samples out of seven",flush=True)
        admin = True
        operator(owner["email"],"grant")
        doc = upload(token)
        knowledge = "/api/knowledge/documents/"+doc
        request("GET",knowledge+"/preview",viewer,expected=403)
        if request("GET",knowledge+"/file",token) != PDF.read_bytes():
            raise RuntimeError("The uploaded PDF differs from the fixture")
        request("POST",knowledge+"/review",token,{"decision":"APPROVED"})
        request("POST",knowledge+"/index",token,expected=202)
        deadline = time.monotonic()+175
        while True:
            meta = request("GET",knowledge,token)
            if meta["index_state"]=="INDEXED":
                break
            if meta["index_state"]=="FAILED" or time.monotonic()>deadline:
                raise RuntimeError("Vietnamese PDF index failed")
            time.sleep(1)
        rows = sql(f"""SELECT source_page,vector_dims(embedding),chunk_id,
                  CASE WHEN source_page=1 THEN content LIKE '%Tài khoản và hồ sơ thử%'
                       ELSE content LIKE '%Khi cảm biến mất tiếp xúc%' END
                  FROM document_chunks WHERE document_id='{doc}' ORDER BY source_page;""").splitlines()
        if len(rows)!=2 or any(not row.startswith(f"{i}|768|") or not row.endswith("|t") for i,row in enumerate(rows,1)):
            raise RuntimeError("Unexpected UTF-8 PDF extraction, pages or vector dimensions")
        chunk = str(uuid.UUID(rows[1].split("|")[2]))
        request("GET",knowledge+"/preview/pages/2",viewer,expected=403)
        request("PUT",knowledge+"/publication",token,{"effective":True})
        if request("GET",knowledge+"/preview",viewer)["page_count"] != 2:
            raise RuntimeError("Wrong PDF preview metadata")
        pages = [request("GET",knowledge+f"/preview/pages/{n}",viewer) for n in (1,2)]
        if pages[0]==pages[1] or any(png_dimensions(p)!=(1170,720) for p in pages):
            raise RuntimeError("Invalid PDF page image")
        print("PASS Vietnamese text on both PDF pages, pgvector 768 and publication restrictions",flush=True)
        question = (f"Tính nhịp tim và SpO₂ trung bình của hồ sơ đã chọn từ {begin} đến trước {end}. "
                    "Đồng thời giải thích theo tài liệu: khi cảm biến không tiếp xúc, ứng dụng phải hiển thị số đo trực tiếp như thế nào?")
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = subprocess.SW_HIDE
        env = dict(os.environ,FH_WIN_QUESTION=question,FH_WIN_PROFILE=profile,FH_WIN_TITLE=TITLE,
                   FH_WIN_READER=viewer,FH_WIN_OWNER=token,FH_WIN_DOC=doc,FH_WIN_CHUNK=chunk,FH_WIN_UID=vid)
        with (work / "native.log").open("xb") as log:
            result = subprocess.run([test / win.EXE],cwd=test,env=env,startupinfo=info,stdin=subprocess.DEVNULL,
                                    stdout=log,stderr=subprocess.STDOUT,timeout=400)
        steps = (test / "progress.txt").read_text().splitlines() if (test / "progress.txt").exists() else []
        print(steps,flush=True)
        if result.returncode or steps != PHASES:
            raise RuntimeError("Inspect "+work.name+" in the private project runtime")
        if granted() or published() or sql(f"SELECT count(*) FROM ai_conversations WHERE user_id='{vid}';")!="0":
            raise RuntimeError("Revocation or deletion missing")
        request("GET",knowledge+"/preview/pages/2",viewer,expected=403)
    finally:
        errors = []
        if doc:
            try:
                if published():
                    request("PUT",knowledge+"/publication",token,{"effective":False})
            except Exception:
                errors.append("document")
        if admin:
            try:
                operator(owner["email"],"revoke")
            except Exception:
                errors.append("admin")
        if profile:
            try:
                if granted():
                    request("DELETE",path+"/grants/"+vid,token,expected=204)
            except Exception:
                errors.append("profile")
        for account in [owner,reader]:
            if account:
                try:
                    request("POST","/api/auth/logout",account["token"],expected=204)
                except Exception:
                    errors.append("logout")
        if errors:
            raise RuntimeError("Review synthetic cleanup: "+",".join(errors))

    audit = sql(f"""SELECT count(*),bool_and(NOT knowledge_admin),
        (SELECT count(*) FROM auth_sessions WHERE user_id IN ('{uid}','{vid}') AND revoked_at IS NULL AND expires_at>now()),
        (SELECT count(*) FROM device_assignments WHERE device_id='{dev}' AND ended_at IS NULL)
        FROM user_accounts WHERE user_id IN ('{uid}','{vid}') AND email LIKE 'local-ai-%@example.test';""")
    if audit != "2|t|0|0" or dev in mqtt.settings()["accounts"] or granted() or published():
        raise RuntimeError("Review test privileges and sessions")
    if (inputs()!=fingerprint or json.loads(backend.ARTIFACT.read_text(encoding="utf-8"))!=artifact or
        ai.source_fingerprint()!=model_source or not ai.matches_running_source()):
        raise RuntimeError("Sources or runtime changed")
    captures = {}
    for name in ["windows-chat.png","windows-source.png"]:
        image = test / name
        png_dimensions(image.read_bytes())
        shutil.copy2(image,win.OUT / "local-windows" / name)
        captures[name] = win.digest(image)
    report = dict(generated_at=datetime.now(timezone.utc).isoformat(),source_files=fingerprint,
                  backend_jar_sha256=artifact["sha256"],ai_source_fingerprint=model_source,
                  chat_model=CONFIG["chat_model"],embedding_model=CONFIG["embedding_model_id"],
                  separate_test_entry=True,windows_exe_same=True,native_qa_sha256=win.digest(test/"data/app.so"),
                  steps=steps,known_valid_samples=4,known_total_samples=7,expected_hr=85,expected_spo2=97.5,
                  native_hybrid_displayed=True,citation_exact_chunk=True,citation_page=2,
                  vietnamese_pdf_text_verified=True,withdrawal_and_profile_revoke_verified=True,
                  conversation_deleted=True,synthetic_cleanup_verified=True,captures=captures,
                  native_file_picker_verified=False,medical_grounding_validated=False,complete_system=False)
    (win.OUT / "windows-assistant-verification.json").write_text(json.dumps(report,indent=2)+"\n", encoding="utf-8")
    print("PASS native Windows hybrid chat, citation and page 2, source withdrawal and profile revocation")


if __name__=="__main__":
    main()
