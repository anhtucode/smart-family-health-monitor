package vn.familyhealth.auth;

import java.nio.charset.StandardCharsets;
import java.time.*;
import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import vn.familyhealth.shared.*;
import static vn.familyhealth.shared.Db.params;

@Service
public class AuthService {
    private final Db db;private final PasswordEncoder passwords;private final Clock clock;private final long sessionHours;
    public AuthService(Db db,PasswordEncoder passwords,Clock clock,@Value("${app.auth.session-hours}") long sessionHours) {
        this.db=db;this.passwords=passwords;this.clock=clock;this.sessionHours=sessionHours;
    }
    public static String email(String value) { return value.trim().toLowerCase(Locale.ROOT); }
    @Transactional
    public Map<String,Object> register(String email,String password,String displayName) {
        if(password.getBytes(StandardCharsets.UTF_8).length>72) throw ApiException.bad("Mật khẩu không được vượt quá 72 byte UTF-8.");
        if(displayName.isBlank()) throw ApiException.bad("Tên không được để trống.");
        UUID id=UUID.randomUUID();
        db.update("INSERT INTO user_accounts(user_id,email,password_hash,display_name) VALUES (:id,:email,:password,:name)",
            params("id",id,"email",email(email),"password",passwords.encode(password),"name",displayName.trim()));
        return publicUser(id);
    }
    @Transactional
    public Map<String,Object> login(String email,String password) {
        if(password.getBytes(StandardCharsets.UTF_8).length>72) throw ApiException.unauthorized();
        var row=db.one("SELECT * FROM user_accounts WHERE email=:email",params("email",email(email)));
        // Always run BCrypt, including unknown accounts, to reduce account-enumeration timing differences.
        String hash=row.map(r->r.get("password_hash").toString()).orElse(DUMMY_HASH);
        boolean correct=passwords.matches(password,hash);
        if(row.isEmpty() || !correct) throw ApiException.unauthorized();
        UUID userId=Db.uuid(row.get(),"user_id");String token=Tokens.generate();
        var expiry=OffsetDateTime.now(clock).plusHours(sessionHours);
        db.update("INSERT INTO auth_sessions(session_id,user_id,token_hash,expires_at) VALUES (:id,:user,:hash,:expiry)",
            params("id",UUID.randomUUID(),"user",userId,"hash",Tokens.hash(token),"expiry",expiry));
        return params("access_token",token,"token_type","Bearer","expires_at",expiry,"user",publicUser(userId));
    }
    private static final String DUMMY_HASH="$2a$12$R9h/cIPz0gi.URNNX3kh2OPST9/PgBkqquzi.Ss7KIUgO2t0jWMUW";
    public Optional<Actor> authenticate(String token) {
        if(!Tokens.validFormat(token)) return Optional.empty();
        return db.one("SELECT u.user_id,u.email,u.display_name,u.knowledge_admin,s.session_id FROM auth_sessions s JOIN user_accounts u ON u.user_id=s.user_id WHERE s.token_hash=:hash AND s.revoked_at IS NULL AND s.expires_at>:now",
            params("hash",Tokens.hash(token),"now",OffsetDateTime.now(clock)))
            .map(r->new Actor(Db.uuid(r,"user_id"),r.get("email").toString(),r.get("display_name").toString(),Boolean.TRUE.equals(r.get("knowledge_admin")),Db.uuid(r,"session_id")));
    }
    public Map<String,Object> publicUser(UUID id) {
        return db.required("SELECT user_id,email,display_name,knowledge_admin,created_at FROM user_accounts WHERE user_id=:id",params("id",id));
    }
    public Optional<Actor> currentSession(UUID user,UUID session) {
        return db.one("SELECT u.user_id,u.email,u.display_name,u.knowledge_admin,s.session_id FROM auth_sessions s JOIN user_accounts u ON u.user_id=s.user_id WHERE s.session_id=:session AND s.user_id=:user AND s.revoked_at IS NULL AND s.expires_at>:now",params("session",session,"user",user,"now",OffsetDateTime.now(clock)))
            .map(r->new Actor(Db.uuid(r,"user_id"),r.get("email").toString(),r.get("display_name").toString(),Boolean.TRUE.equals(r.get("knowledge_admin")),Db.uuid(r,"session_id")));
    }
    public void logout(Actor actor) { db.update("UPDATE auth_sessions SET revoked_at=:now WHERE session_id=:id",params("now",OffsetDateTime.now(clock),"id",actor.sessionId())); }
    @Transactional
    public Map<String,Object> update(Actor actor,String name) {
        if(name.isBlank()) throw ApiException.bad("Tên không được để trống.");
        db.update("UPDATE user_accounts SET display_name=:name WHERE user_id=:id",params("name",name.trim(),"id",actor.userId()));
        return publicUser(actor.userId());
    }
}
