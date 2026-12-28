package vn.familyhealth.knowledge;

import java.io.*;
import java.nio.*;
import java.nio.charset.*;
import java.util.*;
import javax.imageio.ImageIO;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.rendering.*;
import org.springframework.stereotype.Service;
import vn.familyhealth.auth.Actor;
import vn.familyhealth.shared.ApiException;

@Service
public class KnowledgePreview {
    private final KnowledgeService documents;
    public KnowledgePreview(KnowledgeService documents) { this.documents=documents; }
    public Map<String,Object> metadata(Actor a,UUID id) throws IOException {
        var file=documents.file(a,id);Map<String,Object> result;
        if(file.media().equals("text/plain")) {
            String text;
            try { text=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(file.bytes())).toString(); }
            catch(CharacterCodingException e) { throw ApiException.bad("Tệp TXT không phải UTF-8 hợp lệ."); }
            if(text.length()>220000) throw ApiException.bad("Văn bản vượt giới hạn xem trước.");
            result=Map.of("document_id",id,"media_type",file.media(),"text",text);
        } else try(var pdf=Loader.loadPDF(file.bytes())) {
            if(pdf.isEncrypted() || pdf.getNumberOfPages()<1 || pdf.getNumberOfPages()>200) throw ApiException.bad("PDF được bảo vệ hoặc vượt giới hạn 200 trang.");
            result=Map.of("document_id",id,"media_type",file.media(),"page_count",pdf.getNumberOfPages());
        }
        documents.requireReadable(a,id);return result;
    }
    public byte[] page(Actor a,UUID id,int page) throws IOException {
        var file=documents.file(a,id);if(!file.media().equals("application/pdf")) throw ApiException.bad("Tệp không phải PDF.");
        byte[] bytes;
        try(var pdf=Loader.loadPDF(file.bytes());var out=new ByteArrayOutputStream()) {
            if(pdf.isEncrypted() || pdf.getNumberOfPages()>200 || page<1 || page>pdf.getNumberOfPages()) throw ApiException.bad("Trang PDF không hợp lệ.");
            var box=pdf.getPage(page-1).getCropBox();double max=Math.max(box.getWidth(),box.getHeight());
            if(!Double.isFinite(max) || max<=0) throw ApiException.bad("Kích thước trang PDF không hợp lệ.");
            var renderer=new PDFRenderer(pdf);renderer.setSubsamplingAllowed(true);var image=renderer.renderImage(page-1,(float)Math.min(1.5,1600.0/max),ImageType.RGB);
            try { ImageIO.write(image,"png",out); } finally { image.flush(); }
            bytes=out.toByteArray();if(bytes.length>10*1024*1024) throw ApiException.bad("Ảnh trang PDF quá lớn.");
        }
        documents.requireReadable(a,id);return bytes;
    }
}
