package vn.familyhealth;

import com.fasterxml.jackson.databind.*;
import java.time.OffsetDateTime;
import java.util.*;
import java.util.concurrent.*;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpMethod;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.test.web.servlet.request.MockMvcRequestBuilders;
import vn.familyhealth.auth.*;
import vn.familyhealth.family.FamilyService;
import vn.familyhealth.profile.PermissionService;
import vn.familyhealth.shared.*;
import static org.assertj.core.api.Assertions.*;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;
import static vn.familyhealth.shared.Db.params;

@SpringBootTest @AutoConfigureMockMvc @ActiveProfiles("test")
class IdentityIntegrationTest {
    @Autowired MockMvc http;
    @Autowired ObjectMapper json;
    @Autowired Db db;
    @Autowired AuthService auth;
    @Autowired PermissionService permissions;
    @Autowired FamilyService families;
    static final String PASSWORD="Correct-Horse-42!";
    record User(UUID id,String email,String token) {}
    JsonNode call(String method,String path,String token,Object body,int expected) throws Exception {
        var request=MockMvcRequestBuilders.request(HttpMethod.valueOf(method),path);
        if(token!=null) request.header("Authorization","Bearer "+token);
        if(body!=null) request.contentType("application/json").content(json.writeValueAsBytes(body));
        var response=http.perform(request).andExpect(status().is(expected)).andReturn().getResponse();
        return response.getContentAsByteArray().length==0 ? json.nullNode() : json.readTree(response.getContentAsByteArray());
    }
    User user() throws Exception {
        String email=UUID.randomUUID()+"@example.test";
        var registered=call("POST","/api/auth/register",null,Map.of("email",email,"password",PASSWORD,"displayName","Test User"),201);
        var login=call("POST","/api/auth/login",null,Map.of("email",email,"password",PASSWORD),200);
        return new User(UUID.fromString(registered.get("user_id").asText()),email,login.get("access_token").asText());
    }
    UUID family(User u) throws Exception { return UUID.fromString(call("POST","/api/families",u.token(),Map.of("name","My family"),201).get("family_id").asText()); }
    UUID profile(User u) throws Exception { return UUID.fromString(call("POST","/api/profiles",u.token(),Map.of("fullName","Grandparent"),201).get("profile_id").asText()); }
    String invite(User owner,UUID family,User viewer) throws Exception {
        return call("POST","/api/families/"+family+"/invitations",owner.token(),Map.of("email",viewer.email()),201).get("invitation_token").asText();
    }
    void join(User owner,UUID family,User viewer) throws Exception { call("POST","/api/families/invitations/accept",viewer.token(),Map.of("token",invite(owner,family,viewer)),200); }
    Map<String,Object> grant(User viewer,boolean view,boolean receive,boolean alert,boolean edit,boolean device) {
        return Map.of("viewerEmail",viewer.email(),"canViewHealth",view,"canReceiveAlert",receive,"canManageAlert",alert,"canManageProfile",edit,"canManageDevice",device);
    }
    @Test void unauthenticatedAndMalformedTokensCannotRead() throws Exception {
        call("GET","/api/profiles",null,null,401);call("GET","/api/profiles","not-a-token",null,401);
    }
    @Test void passwordsAndSessionTokensAreHashedAndNotReturnedInUserInfo() throws Exception {
        var u=user();var account=db.required("SELECT * FROM user_accounts WHERE user_id=:id",params("id",u.id()));
        assertThat(account.get("password_hash").toString()).startsWith("$2").isNotEqualTo(PASSWORD);
        var session=db.required("SELECT token_hash FROM auth_sessions WHERE user_id=:id",params("id",u.id()));
        assertThat(session.get("token_hash")).isEqualTo(Tokens.hash(u.token())).isNotEqualTo(u.token());
        String me=call("GET","/api/auth/me",u.token(),null,200).toString();
        assertThat(me).doesNotContain("password_hash","token_hash","session_id");
    }
    @Test void duplicateEmailIsCaseInsensitiveAndCannotSelfAssignAdmin() throws Exception {
        var u=user();call("POST","/api/auth/register",null,Map.of("email",u.email().toUpperCase(Locale.ROOT),"password",PASSWORD,"displayName","Duplicate"),409);
        call("POST","/api/auth/register",null,Map.of("email",UUID.randomUUID()+"@example.test","password",PASSWORD,"displayName","Fake admin","knowledgeAdmin",true),400);
        assertThat(call("GET","/api/auth/me",u.token(),null,200).get("knowledge_admin").asBoolean()).isFalse();
    }
    @Test void invalidRegistrationDoesNotPersistAnything() throws Exception {
        String email=UUID.randomUUID()+"@example.test";
        call("POST","/api/auth/register",null,Map.of("email",email,"password","short","displayName","User"),400);
        call("POST","/api/auth/register",null,Map.of("email",email,"password",PASSWORD,"displayName","  "),400);
        assertThat(db.exists("SELECT user_id FROM user_accounts WHERE email=:email",params("email",email))).isFalse();
    }
    @Test void loginRejectsWrongPasswordAndUnknownAccount() throws Exception {
        var u=user();call("POST","/api/auth/login",null,Map.of("email",u.email(),"password","wrong-password"),401);
        call("POST","/api/auth/login",null,Map.of("email",UUID.randomUUID()+"@example.test","password",PASSWORD),401);
    }
    @Test void unicodePasswordsRespectByteLimitWithoutServerErrors() throws Exception {
        var u=user();String longUtf8="ậ".repeat(30);
        call("POST","/api/auth/login",null,Map.of("email",u.email(),"password",longUtf8),401);
        call("POST","/api/auth/register",null,Map.of("email",UUID.randomUUID()+"@example.test","password",longUtf8,"displayName","Too many bytes"),400);
    }
    @Test void logoutAndExpiryTakeEffectOnNextRequest() throws Exception {
        var u=user();call("POST","/api/auth/logout",u.token(),null,204);call("GET","/api/auth/me",u.token(),null,401);
        var v=user();db.update("UPDATE auth_sessions SET expires_at=:past WHERE user_id=:id",params("past",OffsetDateTime.now().minusDays(1),"id",v.id()));
        call("GET","/api/auth/me",v.token(),null,401);
    }
    @Test void usersCanUpdateOnlyOwnAccountFields() throws Exception {
        var u=user();var result=call("PATCH","/api/auth/me",u.token(),Map.of("displayName","Updated"),200);
        assertThat(result.get("display_name").asText()).isEqualTo("Updated");
        call("PATCH","/api/auth/me",u.token(),Map.of("displayName","Updated","knowledgeAdmin",true),400);
    }
    @Test void profileCanExistWithoutAccountAndCreationGrantsManagement() throws Exception {
        var u=user();var p=profile(u);var result=call("GET","/api/profiles/"+p,u.token(),null,200);
        assertThat(result.get("linked_user_id").isNull()).isTrue();
        var rights=call("GET","/api/profiles/"+p+"/permissions",u.token(),null,200);
        assertThat(rights.get("is_manager").asBoolean()).isTrue();assertThat(rights.get("VIEW_HEALTH").asBoolean()).isTrue();
    }
    @Test void cannotBindAnotherPersonsAccountOrDuplicateOwnProfileLink() throws Exception {
        var a=user();var b=user();call("POST","/api/profiles",a.token(),Map.of("fullName","Other","linkedUserId",b.id()),403);
        call("POST","/api/profiles",a.token(),Map.of("fullName","Self","linkedUserId",a.id()),201);
        call("POST","/api/profiles",a.token(),Map.of("fullName","Duplicate self","linkedUserId",a.id()),409);
    }
    @Test void familyMembershipAndProfileLinkDoNotGrantHealthAccess() throws Exception {
        var owner=user();var member=user();UUID f=family(owner);UUID p=profile(owner);join(owner,f,member);
        call("POST","/api/profiles/"+p+"/families",owner.token(),Map.of("familyId",f),204);
        assertThat(call("GET","/api/families/"+f+"/profiles",member.token(),null,200).isEmpty()).isTrue();
        call("GET","/api/profiles/"+p,member.token(),null,403);
        assertThat(permissions.allows(member.id(),p,PermissionService.Permission.VIEW_HEALTH)).isFalse();
        call("PATCH","/api/families/"+f,member.token(),Map.of("name","Stolen"),403);
    }
    @Test void grantAndRevocationUseCurrentDatabaseStateWithoutRelogin() throws Exception {
        var owner=user();var viewer=user();UUID p=profile(owner);
        call("GET","/api/profiles/"+p,viewer.token(),null,403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,true,false,false,false,false),200);
        call("GET","/api/profiles/"+p,viewer.token(),null,200);
        call("PATCH","/api/profiles/"+p,viewer.token(),Map.of("fullName","Forbidden"),403);
        call("DELETE","/api/profiles/"+p+"/grants/"+viewer.id(),owner.token(),null,204);
        call("GET","/api/profiles/"+p,viewer.token(),null,403);
        assertThat(permissions.allows(viewer.id(),p,PermissionService.Permission.VIEW_HEALTH)).isFalse();
        assertThat(db.count("SELECT COUNT(*) FROM audit_logs WHERE target_id=:id AND action='PROFILE_ACCESS_REVOKED'",params("id",p))).isEqualTo(1);
        var recorded=db.required("SELECT details FROM audit_logs WHERE target_id=:id AND action='PROFILE_ACCESS_REVOKED'",params("id",p));
        assertThat(json.readTree(recorded.get("details").toString()).get("viewer_user_id").asText()).isEqualTo(viewer.id().toString());
    }
    @Test void permissionsAreIndependentAndOnlyManagerCanGrant() throws Exception {
        var owner=user();var viewer=user();var third=user();UUID p=profile(owner);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(viewer,false,true,false,false,false),200);
        assertThat(permissions.allows(viewer.id(),p,PermissionService.Permission.RECEIVE_ALERT)).isTrue();
        assertThat(permissions.allows(viewer.id(),p,PermissionService.Permission.VIEW_HEALTH)).isFalse();
        call("PUT","/api/profiles/"+p+"/grants",viewer.token(),grant(third,true,false,false,false,false),403);
        call("GET","/api/profiles/"+p+"/grants",viewer.token(),null,403);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(third,false,false,false,false,false),400);
    }
    @Test void editGrantDoesNotBecomeGrantManagement() throws Exception {
        var owner=user();var editor=user();UUID p=profile(owner);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(editor,false,false,false,true,false),200);
        assertThat(call("PATCH","/api/profiles/"+p,editor.token(),Map.of("fullName","Edited"),200).get("full_name").asText()).isEqualTo("Edited");
        call("DELETE","/api/profiles/"+p+"/grants/"+editor.id(),editor.token(),null,403);
    }
    @Test void familyLeavingKeepsIndependentProfileGrant() throws Exception {
        var owner=user();var member=user();UUID f=family(owner);UUID p=profile(owner);join(owner,f,member);
        call("PUT","/api/profiles/"+p+"/grants",owner.token(),grant(member,true,false,false,false,false),200);
        call("POST","/api/families/"+f+"/leave",member.token(),null,204);
        call("GET","/api/families/"+f,member.token(),null,403);
        call("GET","/api/profiles/"+p,member.token(),null,200);
    }
    @Test void invitationRequiresCorrectRecipientAndCannotBeReused() throws Exception {
        var owner=user();var invited=user();var other=user();UUID f=family(owner);String token=invite(owner,f,invited);
        call("POST","/api/families/invitations/accept",other.token(),Map.of("token",token),403);
        call("POST","/api/families/"+f+"/invitations",owner.token(),Map.of("email",invited.email()),409);
        call("POST","/api/families/invitations/accept",invited.token(),Map.of("token",token),200);
        call("POST","/api/families/invitations/accept",invited.token(),Map.of("token",token),409);
        assertThat(call("GET","/api/families/"+f+"/members",owner.token(),null,200).size()).isEqualTo(2);
    }
    @Test void expiredInvitationCannotBeAccepted() throws Exception {
        var owner=user();var invited=user();UUID f=family(owner);String token=invite(owner,f,invited);
        db.update("UPDATE family_invitations SET expires_at=:past WHERE token_hash=:hash",params("past",OffsetDateTime.now().minusDays(1),"hash",Tokens.hash(token)));
        call("POST","/api/families/invitations/accept",invited.token(),Map.of("token",token),409);
    }
    @Test void lastOwnerCannotLeaveOrDemoteAndManagerCannotCreateOwner() throws Exception {
        var owner=user();var member=user();UUID f=family(owner);join(owner,f,member);
        call("POST","/api/families/"+f+"/leave",owner.token(),null,409);
        call("PUT","/api/families/"+f+"/members/"+owner.id()+"/role",owner.token(),Map.of("role","MEMBER"),409);
        call("PUT","/api/families/"+f+"/members/"+member.id()+"/role",owner.token(),Map.of("role","MANAGER"),204);
        call("PUT","/api/families/"+f+"/members/"+member.id()+"/role",member.token(),Map.of("role","OWNER"),403);
        call("PUT","/api/families/"+f+"/members/"+member.id()+"/role",owner.token(),Map.of("role","OWNER"),204);
        call("POST","/api/families/"+f+"/leave",owner.token(),null,204);
    }
    @Test void concurrentOwnersLeavingCannotMakeFamilyOwnerless() throws Exception {
        var a=user();var b=user();UUID f=family(a);join(a,f,b);
        call("PUT","/api/families/"+f+"/members/"+b.id()+"/role",a.token(),Map.of("role","OWNER"),204);
        var start=new CountDownLatch(1);
        try(var executor=Executors.newVirtualThreadPerTaskExecutor()) {
            var actors=List.of(auth.authenticate(a.token()).orElseThrow(),auth.authenticate(b.token()).orElseThrow());
            var futures=actors.stream().map(actor->executor.submit(()-> {start.await();try {families.leave(actor,f);return 204;} catch(ApiException e) {return e.status();}})).toList();
            start.countDown();var codes=new ArrayList<Integer>();for(var future:futures)codes.add(future.get(15,TimeUnit.SECONDS));
            assertThat(codes).containsExactlyInAnyOrder(204,409);
        }
        assertThat(db.count("SELECT COUNT(*) FROM family_memberships WHERE family_id=:f AND role='OWNER' AND status='ACTIVE'",params("f",f))).isEqualTo(1);
    }
}
