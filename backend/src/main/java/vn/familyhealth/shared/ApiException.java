package vn.familyhealth.shared;

public class ApiException extends RuntimeException {
    private final int status;
    private final String code;
    public ApiException(int status, String code, String message) { super(message); this.status=status; this.code=code; }
    public int status() { return status; }
    public String code() { return code; }
    public static ApiException bad(String message) { return new ApiException(400,"INVALID_INPUT",message); }
    public static ApiException denied() { return new ApiException(403,"FORBIDDEN","Không có quyền thực hiện thao tác này."); }
    public static ApiException missing() { return new ApiException(404,"NOT_FOUND","Không tìm thấy dữ liệu."); }
    public static ApiException conflict(String message) { return new ApiException(409,"CONFLICT",message); }
    public static ApiException unauthorized() { return new ApiException(401,"UNAUTHORIZED","Thông tin xác thực không hợp lệ hoặc phiên đã hết hạn."); }
}
