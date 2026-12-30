import secrets
import uuid
from sqlalchemy import Column, String, ForeignKey, DateTime, Text, Boolean
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from database import Base
from pgvector.sqlalchemy import Vector


def _generate_invite_code() -> str:
    return secrets.token_urlsafe(12)


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String, nullable=False)
    invite_code = Column(String, nullable=True, default=_generate_invite_code)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    secret = relationship("OrganizationSecret", back_populates="organization", uselist=False, cascade="all, delete-orphan")
    documents = relationship("DocumentChunk", back_populates="organization", cascade="all, delete-orphan")
    custom_tools = relationship("CustomTool", back_populates="organization", cascade="all, delete-orphan")
    agents = relationship("AgentDefinition", back_populates="organization", cascade="all, delete-orphan")
    users = relationship("User", back_populates="organization", cascade="all, delete-orphan")

class OrganizationSecret(Base):
    __tablename__ = "organization_secrets"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String, nullable=False)
    encrypted_key = Column(String, nullable=False)
    key_preview = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization")

class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    filename = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    
    embedding = Column(Vector(384), nullable=False)
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization")

class CustomTool(Base):
    __tablename__ = "custom_tools"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    description = Column(String, nullable=False)
    python_code = Column(Text, nullable=False)
    risk_tier = Column(String, nullable=False, default="unknown")
    sandbox_status = Column(String, nullable=False, default="pending")
    sandbox_report = Column(Text, nullable=True)
    requires_approval = Column(Boolean, nullable=False, default=False)
    runtime = Column(String, nullable=False, default="cpu_sandbox")
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization")

class AgentToolBinding(Base):
    __tablename__ = "agent_tool_bindings"

    agent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("agent_definitions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tool_id = Column(
        UUID(as_uuid=True),
        ForeignKey("custom_tools.id", ondelete="CASCADE"),
        primary_key=True,
    )

class AgentDefinition(Base):
    __tablename__ = "agent_definitions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    purpose = Column(String, nullable=False)
    system_prompt = Column(Text, nullable=False)
    provider = Column(String, nullable=False, default="embedroute")
    model_name = Column(String, nullable=False, default="Qwen2.5-0.5B-Instruct")
    base_url = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization", back_populates="agents")
    tool_bindings = relationship(
        "AgentToolBinding",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    mcp_bindings = relationship(
        "AgentMcpBinding",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class McpServer(Base):
    __tablename__ = "mcp_servers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    transport = Column(String, nullable=False, default="http")
    endpoint_url = Column(String, nullable=True)
    auth_header_encrypted = Column(String, nullable=True)
    command = Column(String, nullable=True)
    args_json = Column(Text, nullable=True, default="[]")
    status = Column(String, nullable=False, default="pending")
    last_error = Column(Text, nullable=True)
    discovered_tools_json = Column(Text, nullable=True, default="[]")
    requires_approval = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization")


class AgentMcpBinding(Base):
    __tablename__ = "agent_mcp_bindings"

    agent_id = Column(
        UUID(as_uuid=True),
        ForeignKey("agent_definitions.id", ondelete="CASCADE"),
        primary_key=True,
    )
    server_id = Column(
        UUID(as_uuid=True),
        ForeignKey("mcp_servers.id", ondelete="CASCADE"),
        primary_key=True,
    )

class User(Base):
    __tablename__ = "users"

    uid = Column(String, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True)
    role = Column(String, nullable=False, default="owner")

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    organization = relationship("Organization")


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_uid = Column(String, nullable=True)
    action = Column(String, nullable=False)
    target_type = Column(String, nullable=False)
    target_id = Column(String, nullable=True)
    metadata_json = Column(Text, nullable=True, default="{}")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class UsageLedger(Base):
    __tablename__ = "usage_ledger"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(UUID(as_uuid=True), ForeignKey("agent_definitions.id", ondelete="SET NULL"), nullable=True)
    task_id = Column(String, nullable=True)
    provider = Column(String, nullable=False, default="embedroute")
    model_name = Column(String, nullable=False, default="Qwen2.5-0.5B-Instruct")
    latency_ms = Column(String, nullable=True)
    prompt_chars = Column(String, nullable=True)
    completion_chars = Column(String, nullable=True)
    status = Column(String, nullable=False, default="completed")
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class PendingApproval(Base):
    __tablename__ = "pending_approvals"

    id = Column(String, primary_key=True)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    task_id = Column(String, nullable=False)
    tool_name = Column(String, nullable=False)
    tool_id = Column(String, nullable=False)
    risk_tier = Column(String, nullable=False, default="sensitive")
    args_preview = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="pending")
    decided_by = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    decided_at = Column(DateTime(timezone=True), nullable=True)


class SavedChat(Base):
    __tablename__ = "saved_chats"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    agent_id = Column(UUID(as_uuid=True), ForeignKey("agent_definitions.id", ondelete="SET NULL"), nullable=True)
    session_id = Column(String, nullable=True)
    title = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    organization = relationship("Organization")