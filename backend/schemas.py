from pydantic import BaseModel, ConfigDict
from typing import List, Optional
from datetime import datetime
from uuid import UUID

class OrganizationCreate(BaseModel):
    name: str

class OrganizationResponse(BaseModel):
    id: UUID
    name: str
    invite_code: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OrganizationJoinRequest(BaseModel):
    invite_code: str

class SecretCreate(BaseModel):
    provider: str
    raw_api_key: str

class SecretResponse(BaseModel):
    id: UUID
    provider: str
    key_preview: str
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class SecretUpdate(BaseModel):
    provider: Optional[str] = None
    raw_api_key: Optional[str] = None

class CustomToolCreate(BaseModel):
    name: str
    description: str
    python_code: str
    test_input: str = "sandbox-test"
    runtime: str = "cpu_sandbox"


class ToolSandboxTestRequest(BaseModel):
    name: str = "preview_tool"
    description: str = ""
    python_code: str
    test_input: str = "sandbox-test"


class ToolSandboxTestResponse(BaseModel):
    passed: bool
    risk_tier: str
    requires_approval: bool
    issues: List[str] = []
    test_output: Optional[str] = None
    test_error: Optional[str] = None
    hints: List[str] = []


class ToolApprovalDecision(BaseModel):
    approved: bool


class BoundAgentSummary(BaseModel):
    id: UUID
    name: str

    model_config = ConfigDict(from_attributes=True)


class CustomToolResponse(BaseModel):
    id: UUID
    name: str
    description: str
    python_code: str
    risk_tier: str = "unknown"
    sandbox_status: str = "pending"
    requires_approval: bool = False
    runtime: str = "cpu_sandbox"
    sandbox_report: Optional[str] = None
    bound_agents: List[BoundAgentSummary] = []

    model_config = ConfigDict(from_attributes=True)

class AgentRunRequest(BaseModel):
    org_id: UUID
    prompt: str
    session_id: str
    agent_id: UUID

class AgentDefinitionCreate(BaseModel):
    name: str
    purpose: str
    system_prompt: str
    provider: str = "embedroute"
    model_name: str = "Qwen2.5-0.5B-Instruct"
    base_url: Optional[str] = None
    graph_json: Optional[str] = None
    harness_config_json: Optional[str] = "{}"
    tool_ids: List[UUID] = []
    mcp_server_ids: List[UUID] = []

class AgentDefinitionResponse(BaseModel):
    id: UUID
    name: str
    purpose: str
    system_prompt: str
    provider: str = "embedroute"
    model_name: str
    base_url: Optional[str] = None
    graph_json: Optional[str] = None
    harness_config_json: Optional[str] = "{}"
    tool_ids: List[UUID] = []
    mcp_server_ids: List[UUID] = []
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class McpServerCreate(BaseModel):
    name: str
    transport: str = "http"
    endpoint_url: Optional[str] = None
    auth_header: Optional[str] = None
    command: Optional[str] = None
    args: List[str] = []
    requires_approval: bool = True


class McpServerResponse(BaseModel):
    id: UUID
    name: str
    transport: str
    endpoint_url: Optional[str] = None
    command: Optional[str] = None
    args: List[str] = []
    has_auth_header: bool = False
    status: str = "pending"
    last_error: Optional[str] = None
    discovered_tools: List[dict] = []
    requires_approval: bool = True
    bound_agents: List[BoundAgentSummary] = []
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class McpToolCallRequest(BaseModel):
    tool_name: str
    arguments: dict = {}


class SavedChatCreate(BaseModel):
    title: str
    content: str
    agent_id: Optional[UUID] = None
    session_id: Optional[str] = None


class SavedChatResponse(BaseModel):
    id: UUID
    title: str
    content: str
    agent_id: Optional[UUID] = None
    session_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)