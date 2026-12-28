package vn.familyhealth.knowledge;

import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.auth.AuthService;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

/** Trusted operator entry point only. There is deliberately no HTTP route for this operation. */
@Service
public class KnowledgeAdminService {
    private final Db db;private final AuditService audit;
    public KnowledgeAdminService(Db db,AuditService audit) { this.db=db;this.audit=audit; }
    @Transactional public void setByOperator(String email,boolean enabled) {
        if(email==null || email.isBlank() || email.length()>254) throw ApiException.bad("Email tài khoản không hợp lệ.");
        var account=db.required("SELECT user_id FROM user_accounts WHERE email=:email FOR UPDATE",params("email",AuthService.email(email)));
        var user=Db.uuid(account,"user_id");db.update("UPDATE user_accounts SET knowledge_admin=:enabled WHERE user_id=:id",params("id",user,"enabled",enabled));
        audit.record(null,enabled?"KNOWLEDGE_ADMIN_GRANTED":"KNOWLEDGE_ADMIN_REVOKED","USER_ACCOUNT",user,java.util.Map.of("entry_point","OPERATOR_CLI"));
    }
}
