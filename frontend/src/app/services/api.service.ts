import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

export interface Organization {
  id: string;
  name?: string;
  org_id?: string;
  invite_code?: string;
}

export interface CustomTool {
  id: string;
  name: string;
  description: string;
  python_code: string;
  risk_tier?: string;
  sandbox_status?: string;
  requires_approval?: boolean;
  runtime?: 'cpu_sandbox' | 'gpu_worker';
  sandbox_report?: string | null;
  bound_agents?: BoundAgentSummary[];
}

export interface ToolSandboxReport {
  passed: boolean;
  risk_tier: string;
  requires_approval: boolean;
  issues: string[];
  test_output?: string | null;
  test_error?: string | null;
  hints?: string[];
}

export interface ToolApprovalRequest {
  approval_id: string;
  task_id: string;
  tool_name: string;
  tool_id: string;
  risk_tier: string;
  args_preview: string;
  message: string;
}

export interface BoundAgentSummary {
  id: string;
  name: string;
}

export interface Secret {
  id: string;
  provider: string;
  key_preview: string;
  created_at?: string;
}

export interface AgentDefinition {
  id: string;
  name: string;
  purpose: string;
  system_prompt: string;
  provider?: string;
  model_name: string;
  base_url?: string | null;
  tool_ids?: string[];
  mcp_server_ids?: string[];
  created_at?: string;
}

export interface McpToolSpec {
  name: string;
  description?: string;
  inputSchema?: Record<string, any>;
}

export interface McpServer {
  id: string;
  name: string;
  transport: string;
  endpoint_url?: string | null;
  command?: string | null;
  args?: string[];
  has_auth_header?: boolean;
  status: string;
  last_error?: string | null;
  discovered_tools: McpToolSpec[];
  requires_approval: boolean;
  bound_agents?: BoundAgentSummary[];
  created_at?: string;
}

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private baseUrl = environment.apiUrl;
  private auth = inject(AuthService);

  constructor(private http: HttpClient) {}

  /**
   * Get the current org_id, either from auth service or throw error if not available
   */
  private getOrgId(fallback?: string): string {
    const orgId = this.auth.getOrgId() || fallback;
    if (!orgId) {
      throw new Error('Organization ID not available. User may not be assigned to an organization yet.');
    }
    return orgId;
  }

  syncUser(): Observable<any> {
    return this.http.post(`${this.baseUrl}/users/sync`, {});
  }

  getOrganizations(): Observable<Organization[]> {
    return this.http.get<Organization[]>(`${this.baseUrl}/organizations`);
  }

  createOrganization(name: string): Observable<Organization> {
    return this.http.post<Organization>(`${this.baseUrl}/organizations`, { name });
  }

  joinOrganization(orgId: string, inviteCode: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/organizations/${orgId}/join`, {
      invite_code: inviteCode
    });
  }

  rotateInviteCode(orgId: string): Observable<{ org_id: string; invite_code: string }> {
    return this.http.post<{ org_id: string; invite_code: string }>(
      `${this.baseUrl}/organizations/${orgId}/invite-code/rotate`,
      {}
    );
  }

  // Secret Management
  getSecrets(orgId?: string): Observable<Secret[]> {
    const id = orgId || this.getOrgId();
    return this.http.get<Secret[]>(`${this.baseUrl}/organizations/${id}/secrets`);
  }

  addSecret(orgId: string, provider: string, secretKey: string): Observable<any> {
    const id = orgId || this.getOrgId();
    return this.http.post(`${this.baseUrl}/organizations/${id}/secrets`, {
      provider,
      raw_api_key: secretKey
    });
  }

  updateSecret(orgId: string, secretId: string, provider: string, secretKey: string): Observable<any> {
    const id = orgId || this.getOrgId();
    return this.http.put(`${this.baseUrl}/organizations/${id}/secrets/${secretId}`, {
      provider,
      raw_api_key: secretKey
    });
  }

  deleteSecret(orgId: string, secretId: string): Observable<any> {
    const id = orgId || this.getOrgId();
    return this.http.delete(`${this.baseUrl}/organizations/${id}/secrets/${secretId}`);
  }

  // Custom Tool Management
  getCustomTools(_orgId?: string): Observable<CustomTool[]> {
    return this.http.get<CustomTool[]>(`${this.baseUrl}/tools`);
  }

  createCustomTool(
    _orgId: string | undefined,
    name: string,
    description: string,
    pythonCode: string,
    testInput: string = 'sandbox-test',
    runtime: 'cpu_sandbox' | 'gpu_worker' = 'cpu_sandbox'
  ): Observable<CustomTool> {
    return this.http.post<CustomTool>(`${this.baseUrl}/tools`, {
      name: name,
      description: description,
      python_code: pythonCode,
      test_input: testInput,
      runtime
    });
  }

  updateCustomTool(
    toolId: string,
    name: string,
    description: string,
    pythonCode: string,
    testInput: string = 'sandbox-test',
    runtime: 'cpu_sandbox' | 'gpu_worker' = 'cpu_sandbox'
  ): Observable<CustomTool> {
    return this.http.put<CustomTool>(`${this.baseUrl}/tools/${toolId}`, {
      name: name,
      description: description,
      python_code: pythonCode,
      test_input: testInput,
      runtime
    });
  }

  deleteCustomTool(toolId: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/tools/${toolId}`);
  }

  sandboxTestTool(
    name: string,
    description: string,
    pythonCode: string,
    testInput: string = 'sandbox-test'
  ): Observable<ToolSandboxReport> {
    return this.http.post<ToolSandboxReport>(`${this.baseUrl}/tools/sandbox-test`, {
      name,
      description,
      python_code: pythonCode,
      test_input: testInput
    });
  }

  respondToolApproval(approvalId: string, approved: boolean): Observable<any> {
    return this.http.post(`${this.baseUrl}/agents/tool-approvals/${approvalId}`, {
      approved
    });
  }

  uploadDocument(_orgId?: string, file?: File): Observable<any> {
    const formData = new FormData();
    if (file) {
      formData.append('file', file, file.name);
    }
    return this.http.post(`${this.baseUrl}/documents/upload`, formData);
  }

  // Document management
  getDocuments(_orgId?: string): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/documents`);
  }

  deleteDocument(_orgId: string, filename: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/documents?filename=${encodeURIComponent(filename)}`);
  }

  // Agent definitions
  getAgents(): Observable<AgentDefinition[]> {
    return this.http.get<AgentDefinition[]>(`${this.baseUrl}/agents`);
  }

  createAgent(
    name: string,
    purpose: string,
    systemPrompt: string,
    modelName: string,
    toolIds: string[] = [],
    mcpServerIds: string[] = [],
    provider: string = 'google',
    baseUrl?: string
  ): Observable<AgentDefinition> {
    return this.http.post<AgentDefinition>(`${this.baseUrl}/agents`, {
      name,
      purpose,
      system_prompt: systemPrompt,
      provider,
      model_name: modelName,
      base_url: baseUrl || null,
      tool_ids: toolIds,
      mcp_server_ids: mcpServerIds
    });
  }

  updateAgent(
    agentId: string,
    name: string,
    purpose: string,
    systemPrompt: string,
    modelName: string,
    toolIds: string[] = [],
    mcpServerIds: string[] = [],
    provider: string = 'google',
    baseUrl?: string
  ): Observable<AgentDefinition> {
    return this.http.put<AgentDefinition>(`${this.baseUrl}/agents/${agentId}`, {
      name,
      purpose,
      system_prompt: systemPrompt,
      provider,
      model_name: modelName,
      base_url: baseUrl || null,
      tool_ids: toolIds,
      mcp_server_ids: mcpServerIds
    });
  }

  // Governance & Accelerated Runtime
  getProviders(): Observable<any> {
    return this.http.get<any>(`${this.baseUrl}/governance/providers`);
  }

  getUsageSummary(): Observable<any> {
    return this.http.get<any>(`${this.baseUrl}/governance/usage`);
  }

  getAuditLogs(limit: number = 50): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/governance/audit-logs?limit=${limit}`);
  }

  getHealth(): Observable<any> {
    return this.http.get<any>(`${this.baseUrl}/health`);
  }

  // MCP Servers
  getMcpServers(): Observable<McpServer[]> {
    return this.http.get<McpServer[]>(`${this.baseUrl}/mcp/servers`);
  }

  createMcpServer(payload: {
    name: string;
    transport: string;
    endpoint_url?: string;
    auth_header?: string;
    requires_approval?: boolean;
  }): Observable<McpServer> {
    return this.http.post<McpServer>(`${this.baseUrl}/mcp/servers`, payload);
  }

  deleteMcpServer(serverId: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/mcp/servers/${serverId}`);
  }

  discoverMcpServer(serverId: string): Observable<McpServer> {
    return this.http.post<McpServer>(`${this.baseUrl}/mcp/servers/${serverId}/discover`, {});
  }

  deleteAgent(agentId: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/agents/${agentId}`);
  }

  runAgent(orgId: string | undefined, agentId: string, sessionId: string, prompt: string): Observable<any> {
    const id = orgId || this.getOrgId();
    return this.http.post(`${this.baseUrl}/agents/run`, {
      org_id: id,
      agent_id: agentId,
      prompt: prompt,
      session_id: sessionId
    });
  }

  // Saved Chats
  getSavedChats(_orgId?: string): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/chats`);
  }

  saveChat(_orgId: string | undefined, title: string, content: string, agentId?: string, sessionId?: string): Observable<any> {
    return this.http.post<any>(`${this.baseUrl}/chats`, {
      title,
      content,
      agent_id: agentId,
      session_id: sessionId
    });
  }

  updateChat(chatId: string, title: string, content: string): Observable<any> {
    return this.http.put<any>(`${this.baseUrl}/chats/${chatId}`, {
      title,
      content
    });
  }

  deleteChat(chatId: string): Observable<any> {
    return this.http.delete(`${this.baseUrl}/chats/${chatId}`);
  }
}