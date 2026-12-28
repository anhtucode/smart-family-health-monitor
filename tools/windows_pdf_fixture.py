"""Generate a fixed technical fixture with selectable Vietnamese text for PDFBox."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".tools/pdf-fixture"))
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from pypdf import PdfReader
import pymupdf

PATH = ROOT / "output/pdf/kiem-thu-hien-thi.pdf"
W, H = 780, 480


def main():
    PATH.parent.mkdir(exist_ok=True)
    for name, style in (("Body","Regular"), ("Bold","Bold")):
        pdfmetrics.registerFont(TTFont(name,str(ROOT / f"client/assets/fonts/Roboto-{style}.ttf")))
    canvas = Canvas(str(PATH),pagesize=(W,H),invariant=1,pageCompression=1)
    canvas.setTitle("Kiểm thử giao diện giám sát")
    canvas.setAuthor("Smart Family Health")
    def line(x,y,text,size=18,color="#153647",bold=False):
        font = "Bold" if bold else "Body"
        if pdfmetrics.stringWidth(text,font,size) + x > W - 32:
            raise ValueError("Text overflow: "+text)
        if any(ord(c) not in pdfmetrics.getFont(font).face.charWidths for c in text):
            raise ValueError("Missing glyph: "+text)
        canvas.setFillColor(color)
        canvas.setFont(font,size)
        canvas.drawString(x,H-y,text)
    def page(n):
        canvas.setFillColor("#F5FAF9")
        canvas.rect(0,0,W,H,fill=1,stroke=0)
        canvas.setFillColor("#087F80")
        canvas.rect(0,H-8,W,8,fill=1,stroke=0)
        line(44,51,"SMART FAMILY HEALTH",14,"#006D6E",True)
        line(566,51,"KIỂM THỬ PHẦN MỀM",14,"#006D6E",True)
        canvas.setStrokeColor("#B4CFCE")
        canvas.line(44,64,736,64)
        line(44,445,"Tài liệu mô phỏng dùng để kiểm thử ứng dụng",14,"#44626B")
        line(699,445,f"{n} / 2",14,"#44626B",True)
    page(1)
    line(44,130,"Tài khoản và hồ sơ thử",32,bold=True)
    line(44,183,"Mỗi lượt kiểm thử sử dụng hai tài khoản riêng.",21)
    line(44,237,"Người quản lý",18,"#006D6E",True)
    line(44,269,"Tạo hồ sơ thử và cấp quyền xem cho người đọc.",20)
    line(44,331,"Người đọc",18,"#006D6E",True)
    line(44,363,"Chọn hồ sơ trước khi đặt câu hỏi về dữ liệu đã lưu.",20)
    canvas.showPage()
    page(2)
    line(44,118,"Khi cảm biến mất tiếp xúc",32,bold=True)
    line(44,168,"Hiển thị trên màn hình giám sát",18,"#006D6E",True)
    line(44,203,"Khi cảm biến không có tiếp xúc, ứng dụng hiển thị trạng thái",20)
    line(44,232,"“Chưa có tiếp xúc cảm biến” và ẩn giá trị nhịp tim, SpO2.",20)
    line(44,284,"Số đo trực tiếp",18,"#006D6E",True)
    line(44,319,"Ứng dụng không hiển thị số đo cũ như số đo trực tiếp.",20)
    line(44,348,"Người dùng vẫn xem được những mẫu đã lưu ở mục Lịch sử.",20)
    canvas.showPage()
    canvas.save()
    reader = PdfReader(PATH)
    assert len(reader.pages)==2
    for i,expected in enumerate(("Tài khoản và hồ sơ thử","Khi cảm biến mất tiếp xúc")):
        if expected not in reader.pages[i].extract_text():
            raise RuntimeError("Vietnamese extraction failed")
    previews = ROOT / "client/build/qa-pdf"
    previews.mkdir(exist_ok=True)
    with pymupdf.open(PATH) as doc:
        for i,p in enumerate(doc):
            p.get_pixmap().save(previews / f"page-{i+1}.png")
    print("PASS Vietnamese PDF round-trip and both rendered pages")


if __name__=="__main__":
    main()
