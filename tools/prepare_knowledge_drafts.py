"""Record local draft metadata/checksums only; no account, ingestion or publication calls."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
FOLDER=ROOT/'docs/knowledge-seed'
DOCUMENTS=[
    {'file':'spo2-pulse-basics-vi.txt','title':'Ghi chú tham khảo tiếng Việt: SpO2 và nhịp mạch',
     'publisher':'Ghi chú nhóm đồ án, tham khảo FDA','version':'DRAFT-VI-2026-12-12.2',
     'sourceUrl':'https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics',
     'source_publisher':'FDA','source_title':'Pulse Oximeter Basics'},
    {'file':'max30102-overview-vi.txt','title':'Ghi chú tham khảo tiếng Việt: tổng quan MAX30102',
     'publisher':'Ghi chú nhóm đồ án, tham khảo Analog Devices','version':'DRAFT-VI-2026-12-12.1',
     'sourceUrl':'https://www.analog.com/en/products/max30102.html',
     'source_publisher':'Analog Devices','source_title':'MAX30102 Product Info; datasheet Rev. 1',
     'additional_source_url':'https://www.analog.com/media/en/technical-documentation/data-sheets/MAX30102.pdf'},
    {'file':'ppg-principles-vi.txt','title':'Nguyên lý đo quang thể tích (PPG)',
     'publisher':'Ghi chú nhóm đồ án, tham khảo John Allen (2007)','version':'DRAFT-VI-2026-12-12.2',
     'sourceUrl':'https://pubmed.ncbi.nlm.nih.gov/17322588/',
     'source_publisher':'IOP Publishing, Physiological Measurement',
     'source_title':'Photoplethysmography and its application in clinical physiological measurement'},
    {'file':'measurement-process-vi.txt','title':'Quy trình tham khảo khi dùng máy đo SpO2 kẹp ngón tay',
     'publisher':'Ghi chú nhóm đồ án, tham khảo FDA','version':'DRAFT-VI-2026-12-12.1',
     'sourceUrl':'https://www.fda.gov/consumers/consumer-updates/pulse-oximeter-basics',
     'source_publisher':'FDA','source_title':'Pulse Oximeter Basics'},
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Validate the existing manifest without modifying it')
    args = parser.parse_args()
    target = FOLDER / 'manifest.json'
    previous = json.loads(target.read_text(encoding='utf-8')) if target.is_file() else {}
    old = {(d['file'], d['version']):d for d in previous.get('documents', [])}
    filenames = {entry['file'] for entry in DOCUMENTS}
    if len(filenames) != len(DOCUMENTS) or filenames != {p.name for p in FOLDER.glob('*.txt')}:
        raise RuntimeError('Duplicate, missing or untracked draft')
    documents=[]
    for entry in DOCUMENTS:
        path=(FOLDER/entry['file']).resolve()
        if path.parent!=FOLDER.resolve() or not path.is_file():raise RuntimeError('Missing or unexpected knowledge draft path')
        content=path.read_bytes();text=content.decode('utf-8')
        if not content or len(content)>10000:raise RuntimeError('Unexpected knowledge draft size')
        for key in ('title','publisher','version','sourceUrl','source_title','source_publisher'):
            if not entry[key].strip():raise RuntimeError(f'Missing {key} for {path.name}')
        for key in ('sourceUrl','additional_source_url'):
            if key in entry and (not entry[key].startswith('https://') or entry[key] not in text.splitlines()):
                raise RuntimeError(f'Check {key} in {path.name}')
        documents.append({**entry,'sha256':hashlib.sha256(content).hexdigest(),'bytes':len(content),
                          'space_delimited_word_count':len(text.split()),'language':'vi','prepared_note':True,
                          'review_state':'NOT_IMPORTED_OR_APPROVED','source_consulted_on':'2026-12-12'})
    manifest={'generated_at':datetime.now(timezone.utc).isoformat(),'documents':documents,'database_changed':False,
              'documents_uploaded':False,'documents_approved':False,'documents_published':False,
              'medical_grounding_quality_validated':False,'complete_system':False}
    for doc in documents:
        prior = old.get((doc['file'],doc['version']))
        if prior is not None and prior != doc:
            raise RuntimeError(f"Draft changed without a new version: {doc['file']}")
    if args.check:
        if not previous.get('generated_at') or previous != {**manifest,'generated_at':previous['generated_at']}:
            raise RuntimeError('Draft manifest does not match current files and review state')
    else:
        target.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"Verified {len(documents)} local drafts. No ingestion, approval, publication or role changes.")


if __name__=='__main__':main()
