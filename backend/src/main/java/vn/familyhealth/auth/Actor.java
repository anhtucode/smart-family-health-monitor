package vn.familyhealth.auth;

import java.util.UUID;
public record Actor(UUID userId,String email,String displayName,boolean knowledgeAdmin,UUID sessionId) {}
