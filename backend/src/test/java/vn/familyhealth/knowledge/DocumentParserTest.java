package vn.familyhealth.knowledge;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.apache.pdfbox.pdmodel.*;
import org.apache.pdfbox.pdmodel.font.*;
import org.junit.jupiter.api.Test;
import static org.assertj.core.api.Assertions.*;

class DocumentParserTest {
    private final DocumentParser parser=new DocumentParser();
    @Test void pdfChunksRetainActualOneBasedPageAndDoNotMergeDifferentPages() throws Exception {
        try(var pdf=new PDDocument();var out=new ByteArrayOutputStream()) {
            for(String text:List.of("First page: PPG requires contact.","Second page: inspect signal quality.")) {
                var page=new PDPage();pdf.addPage(page);
                try(var content=new PDPageContentStream(pdf,page)) { content.beginText();content.setFont(new PDType1Font(Standard14Fonts.FontName.HELVETICA),12);content.newLineAtOffset(60,700);content.showText(text);content.endText(); }
            }
            pdf.save(out);var chunks=parser.parse(out.toByteArray(),"application/pdf");
            assertThat(chunks).hasSize(2);assertThat(chunks.get(0).page()).isEqualTo(1);assertThat(chunks.get(1).page()).isEqualTo(2);
            assertThat(chunks.get(0).content()).contains("First page").doesNotContain("Second page");assertThat(chunks.get(1).content()).contains("Second page");
        }
    }
    @Test void unicodeChunksPreserveCodePointsAndOverlapWithStableIndices() throws Exception {
        String text="\ufeff"+"🫀".repeat(1800);var chunks=parser.parse(text.getBytes(StandardCharsets.UTF_8),"text/plain");
        assertThat(chunks).hasSize(2);assertThat(chunks.get(0).content().codePointCount(0,chunks.get(0).content().length())).isEqualTo(1000);
        assertThat(chunks.get(1).content().codePointCount(0,chunks.get(1).content().length())).isEqualTo(950);
        assertThat(chunks.get(0).index()).isZero();assertThat(chunks.get(1).index()).isEqualTo(1);assertThat(chunks.get(0).page()).isNull();
        assertThat(chunks.stream().map(DocumentParser.Chunk::content)).allMatch(s->s.codePoints().allMatch(c->c==0x1FAC0));
    }
    @Test void invalidBinaryOversizedBlankAndScannedDocumentsDoNotProduceInventedText() throws Exception {
        for(byte[] data:List.of(new byte[]{(byte)0xFF},"a\u0000b".getBytes(StandardCharsets.UTF_8),new byte[0],"x".repeat(220001).getBytes(StandardCharsets.UTF_8)))
            assertThatThrownBy(()->parser.parse(data,"text/plain")).isInstanceOf(IOException.class);
        assertThatThrownBy(()->parser.parse("%PDF-corrupt".getBytes(StandardCharsets.UTF_8),"application/pdf")).isInstanceOf(IOException.class);
        try(var pdf=new PDDocument();var out=new ByteArrayOutputStream()) { pdf.addPage(new PDPage());pdf.save(out);assertThatThrownBy(()->parser.parse(out.toByteArray(),"application/pdf")).isInstanceOf(IOException.class).hasMessageContaining("No extractable text"); }
    }
    @Test void vectorEncodingRejectsZeroNonFiniteAndWrongDimensions() {
        assertThat(KnowledgeVectors.vector(List.of(1.0,0.0,-0.5),3)).isEqualTo("[1.0,0.0,-0.5]");
        for(var vector:List.of(List.of(0.0,0.0),List.of(Double.NaN,1.0),List.of(Double.POSITIVE_INFINITY,1.0),List.of(1.0)))
            assertThatThrownBy(()->KnowledgeVectors.vector(vector,2)).isInstanceOf(vn.familyhealth.shared.ApiException.class);
    }
}
