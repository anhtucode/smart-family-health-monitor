CREATE TABLE user_accounts (
    user_id UUID PRIMARY KEY,
    email VARCHAR(254) NOT NULL UNIQUE CHECK (email = LOWER(email)),
    password_hash VARCHAR(100) NOT NULL,
    display_name VARCHAR(120) NOT NULL,
    knowledge_admin BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE families (
    family_id UUID PRIMARY KEY,
    created_by UUID NOT NULL REFERENCES user_accounts(user_id),
    name VARCHAR(120) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE family_memberships (
    membership_id UUID PRIMARY KEY,
    family_id UUID NOT NULL REFERENCES families(family_id),
    user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    role VARCHAR(16) NOT NULL CHECK (role IN ('OWNER','MANAGER','MEMBER')),
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','LEFT')),
    UNIQUE(family_id,user_id)
);
CREATE TABLE health_profiles (
    profile_id UUID PRIMARY KEY,
    linked_user_id UUID UNIQUE REFERENCES user_accounts(user_id),
    full_name VARCHAR(120) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE family_profile_links (
    link_id UUID PRIMARY KEY,
    family_id UUID NOT NULL REFERENCES families(family_id),
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    UNIQUE(family_id,profile_id)
);
CREATE TABLE profile_manager_grants (
    manager_grant_id UUID PRIMARY KEY,
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    manager_user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','REVOKED')),
    UNIQUE(profile_id,manager_user_id)
);
CREATE TABLE profile_access_grants (
    grant_id UUID PRIMARY KEY,
    profile_id UUID NOT NULL REFERENCES health_profiles(profile_id),
    viewer_user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    can_view_health BOOLEAN NOT NULL DEFAULT FALSE,
    can_receive_alert BOOLEAN NOT NULL DEFAULT FALSE,
    can_manage_alert BOOLEAN NOT NULL DEFAULT FALSE,
    can_manage_profile BOOLEAN NOT NULL DEFAULT FALSE,
    can_manage_device BOOLEAN NOT NULL DEFAULT FALSE,
    status VARCHAR(16) NOT NULL CHECK (status IN ('ACTIVE','REVOKED')),
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(profile_id,viewer_user_id)
);
-- Technical support tables; these are not additional business Use Cases.
CREATE TABLE auth_sessions (
    session_id UUID PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES user_accounts(user_id),
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE family_invitations (
    invitation_id UUID PRIMARY KEY,
    family_id UUID NOT NULL REFERENCES families(family_id),
    invited_email VARCHAR(254) NOT NULL,
    invited_by UUID NOT NULL REFERENCES user_accounts(user_id),
    token_hash VARCHAR(64) NOT NULL UNIQUE,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    accepted_at TIMESTAMP WITH TIME ZONE,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- Audit is common to all modules; it is the 24th logical table in the baseline.
CREATE TABLE audit_logs (
    audit_id UUID PRIMARY KEY,
    actor_user_id UUID REFERENCES user_accounts(user_id),
    action VARCHAR(80) NOT NULL,
    target_type VARCHAR(50) NOT NULL,
    target_id UUID NOT NULL,
    details TEXT NOT NULL,
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX memberships_by_user ON family_memberships(user_id,status);
CREATE INDEX profile_managers_by_user ON profile_manager_grants(manager_user_id,status);
CREATE INDEX profile_viewers_by_user ON profile_access_grants(viewer_user_id,status);
CREATE INDEX sessions_by_user ON auth_sessions(user_id);
