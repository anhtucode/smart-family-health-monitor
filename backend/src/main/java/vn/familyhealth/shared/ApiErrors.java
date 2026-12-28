package vn.familyhealth.shared;

import java.util.Map;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.multipart.MaxUploadSizeExceededException;
import org.springframework.web.bind.MissingServletRequestParameterException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;

@RestControllerAdvice
public class ApiErrors {
    @ExceptionHandler(ApiException.class)
    ResponseEntity<?> domain(ApiException e) { return response(e.status(),e.code(),e.getMessage()); }
    @ExceptionHandler({MethodArgumentNotValidException.class,HttpMessageNotReadableException.class,MethodArgumentTypeMismatchException.class,MissingServletRequestParameterException.class,MissingServletRequestPartException.class})
    ResponseEntity<?> invalid(Exception e) { return response(400,"INVALID_INPUT","Dữ liệu yêu cầu không hợp lệ."); }
    @ExceptionHandler(DataIntegrityViolationException.class)
    ResponseEntity<?> constraint(DataIntegrityViolationException e) { return response(409,"CONFLICT","Dữ liệu xung đột với ràng buộc hệ thống."); }
    @ExceptionHandler(MaxUploadSizeExceededException.class)
    ResponseEntity<?> uploadLimit(MaxUploadSizeExceededException e) { return response(413,"UPLOAD_TOO_LARGE","Tài liệu tối đa 10 MiB."); }
    private ResponseEntity<?> response(int status,String code,String message) {
        return ResponseEntity.status(status).body(Map.of("error",Map.of("code",code,"message",message)));
    }
}
