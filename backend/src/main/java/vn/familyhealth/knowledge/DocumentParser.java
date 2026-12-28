package vn.familyhealth.knowledge;

import java.io.*;
import java.nio.*;
import java.nio.charset.*;
import java.util.*;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.text.PDFTextStripper;
import org.springframework.stereotype.Component;

/** Bounded, page-preserving extraction. Scanned PDFs require a separately reviewed OCR version. */
@Component
public class DocumentParser {
    public record Chunk(int index,String content,Integer page) {}
    private static final int MAX_CHARS=220000,CHUNK_POINTS=1000,OVERLAP_POINTS=150,MAX_CHUNKS=300;
    public List<Chunk> parse(byte[] bytes,String media) throws IOException {
        if(bytes.length==0 || bytes.length>KnowledgeStorage.MAX_BYTES) throw new IOException("Document size limit");
        var chunks=new ArrayList<Chunk>();int total=0;
        if(media.equals("text/plain")) {
            String text=StandardCharsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString();
            if(text.startsWith("\ufeff")) text=text.substring(1);
            if(text.length()>MAX_CHARS || text.codePoints().anyMatch(c->Character.isISOControl(c) && c!='\n' && c!='\r' && c!='\t')) throw new IOException("Text exceeds limit or has binary control characters");
            add(chunks,text,null);
        } else if(media.equals("application/pdf")) {
            try(var pdf=Loader.loadPDF(bytes)) {
                if(pdf.isEncrypted() || !pdf.getCurrentAccessPermission().canExtractContent() || pdf.getNumberOfPages()>200) throw new IOException("Unsupported protected or oversized PDF");
                var stripper=new PDFTextStripper();stripper.setSortByPosition(true);
                for(int page=1;page<=pdf.getNumberOfPages();page++) {
                    stripper.setStartPage(page);stripper.setEndPage(page);var out=new BoundedWriter(MAX_CHARS-total);stripper.writeText(pdf,out);String text=out.toString();total+=text.length();add(chunks,text,page);
                }
            }
        } else throw new IOException("Unsupported document type");
        if(chunks.isEmpty()) throw new IOException("No extractable text; OCR is not implemented");
        return List.copyOf(chunks);
    }
    private static void add(List<Chunk> chunks,String text,Integer page) throws IOException {
        String normalized=text.replace("\r\n","\n").replace('\r','\n').strip();int[] points=normalized.codePoints().toArray();
        for(int start=0;start<points.length;) {
            int end=Math.min(start+CHUNK_POINTS,points.length);String content=new String(points,start,end-start).strip();
            if(!content.isEmpty()) chunks.add(new Chunk(chunks.size(),content,page));
            if(chunks.size()>MAX_CHUNKS) throw new IOException("Too many chunks");
            if(end==points.length) break;start=end-OVERLAP_POINTS;
        }
    }
    private static final class BoundedWriter extends Writer {
        private final StringBuilder text=new StringBuilder();private final int limit;
        BoundedWriter(int limit) { this.limit=limit; }
        @Override public void write(char[] chars,int offset,int count) throws IOException { if(count>limit-text.length()) throw new IOException("Extracted text limit");text.append(chars,offset,count); }
        @Override public void flush() {} @Override public void close() {} @Override public String toString() { return text.toString(); }
    }
}
