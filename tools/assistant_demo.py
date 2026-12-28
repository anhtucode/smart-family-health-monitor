"""Build an offline walkthrough from verified local AI captures, with no live requests."""
import json
from live_assistant_check import ROOT, sources
from monitoring_demo import render


def main():
    report = json.loads((ROOT / 'output/local-assistant-verification.json').read_text(encoding='utf-8'))
    if report['source_files'] != sources() or not all(report.get(key) is True for key in (
            'synthetic_cleanup_verified', 'actual_hybrid_with_citation', 'chat_redacted_on_grant_revoke',
            'cited_source_opened_and_withdrawn', 'uploaded_reviewed_indexed_published_via_flutter')):
        raise RuntimeError('Run live_assistant_check.py with the current sources first')
    views = [
        ('hybrid', 'Hỏi về hồ sơ', 'Số liệu nào được dùng để trả lời?',
         'Người xem chọn một hồ sơ đã được chia sẻ. Máy chủ kiểm tra quyền và tính trung bình trên các mẫu hợp lệ. Trợ lý kết hợp kết quả với tài liệu kỹ thuật có trích dẫn.'),
        ('knowledge', 'Hỏi kiến thức', 'Khi nào ứng dụng ẩn số đo?',
         'Người dùng hỏi về tình trạng mất tiếp xúc cảm biến mà không chọn hồ sơ. Trợ lý tìm thông tin trong tài liệu đã duyệt và công bố. Liên kết [1] dẫn đến nguồn được sử dụng.'),
        ('source', 'Đọc nguồn', 'Đối chiếu câu trả lời với tài liệu gốc',
         'Màn hình này mở từ trích dẫn trong câu trả lời. Sau khi quản trị viên ngừng công bố tài liệu, ứng dụng ẩn cả phần xem trước lẫn câu trả lời dựa trên nguồn đó.'),
    ]
    render(report, views, 'local-assistant', 'Demo_Tro_ly_AI.html',
           'Trợ lý AI tra cứu số đo và tài liệu',
           [('Mẫu hợp lệ trong phiên thử', f"{report['valid_samples']} / {report['synthetic_measurements']}"),
            ('Câu hỏi gửi đến mô hình', report['actual_model_questions'])],
           'Ảnh từ Flutter Test với mô hình chạy trên máy. Số đo và tài liệu kỹ thuật đều là dữ liệu kiểm thử. Kết quả chưa được đánh giá về y khoa.')


if __name__ == '__main__':
    main()
