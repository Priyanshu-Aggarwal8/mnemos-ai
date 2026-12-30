import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService, AgentDefinition, CustomTool, McpServer } from '../../services/api.service';
import { ToastService } from '../../services/toast.service';

@Component({
  selector: 'app-create-agent',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './create-agent.component.html',
  styleUrl: './create-agent.component.scss'
})
export class CreateAgentComponent implements OnInit {
  agentName = '';
  agentPurpose = '';
  systemPrompt = 'You are a helpful enterprise AI assistant. Use tools and documents when relevant.';
  provider = 'google';
  baseUrl = '';
  modelName = 'gemini-2.5-flash';
  selectedToolIds: string[] = [];
  selectedMcpServerIds: string[] = [];
  isSaving = false;
  isEditing = false;
  editingAgentId: string | null = null;
  savedAgents: AgentDefinition[] = [];
  availableTools: CustomTool[] = [];
  availableMcpServers: McpServer[] = [];

  readonly providerOptions = [
    { id: 'google', label: 'Google Gemini (BYOK)' },
    { id: 'nvidia', label: 'NVIDIA NIM (free dev tier)' },
    { id: 'embedroute', label: 'EmbedRoute Local GPU (zero CUDA)' },
    { id: 'ollama', label: 'Ollama Local' },
    { id: 'openai_compatible', label: 'Custom OpenAI-Compatible' }
  ];

  readonly modelsByProvider: Record<string, string[]> = {
    google: ['gemini-2.5-flash', 'gemini-2.0-flash', 'gemini-1.5-pro', 'gemini-1.5-flash'],
    nvidia: [
      'meta/llama-3.1-8b-instruct',
      'meta/llama-3.3-70b-instruct',
      'nvidia/nemotron-mini-4b-instruct',
      'nvidia/llama-3.1-nemotron-70b-instruct'
    ],
    embedroute: ['Qwen2.5-0.5B-Instruct'],
    ollama: ['qwen2.5:1.5b', 'llama3.2:1b', 'llama3.2:3b'],
    openai_compatible: ['default']
  };

  get modelOptions(): string[] {
    return this.modelsByProvider[this.provider] || ['default'];
  }

  onProviderChange(): void {
    const options = this.modelOptions;
    if (options.length > 0 && !options.includes(this.modelName)) {
      this.modelName = options[0];
    }
  }

  constructor(private api: ApiService, private toast: ToastService) {}

  ngOnInit(): void {
    this.loadAgents();
    this.loadTools();
    this.loadMcpServers();
  }

  loadAgents(): void {
    this.api.getAgents().subscribe({
      next: (agents) => (this.savedAgents = agents),
      error: (err) => console.error('Failed to load agents', err)
    });
  }

  loadTools(): void {
    this.api.getCustomTools().subscribe({
      next: (tools) => (this.availableTools = tools || []),
      error: (err) => console.error('Failed to load tools', err)
    });
  }

  loadMcpServers(): void {
    this.api.getMcpServers().subscribe({
      next: (servers) => (this.availableMcpServers = servers || []),
      error: (err) => console.error('Failed to load MCP servers', err)
    });
  }

  isMcpSelected(serverId: string): boolean {
    return this.selectedMcpServerIds.includes(serverId);
  }

  toggleMcpServer(serverId: string): void {
    if (this.isMcpSelected(serverId)) {
      this.selectedMcpServerIds = this.selectedMcpServerIds.filter((id) => id !== serverId);
    } else {
      this.selectedMcpServerIds = [...this.selectedMcpServerIds, serverId];
    }
  }

  isToolSelected(toolId: string): boolean {
    return this.selectedToolIds.includes(toolId);
  }

  toggleTool(toolId: string): void {
    if (this.isToolSelected(toolId)) {
      this.selectedToolIds = this.selectedToolIds.filter((id) => id !== toolId);
    } else {
      this.selectedToolIds = [...this.selectedToolIds, toolId];
    }
  }

  resetForm(): void {
    this.isEditing = false;
    this.editingAgentId = null;
    this.agentName = '';
    this.agentPurpose = '';
    this.systemPrompt = 'You are a helpful enterprise AI assistant. Use tools and documents when relevant.';
    this.provider = 'google';
    this.baseUrl = '';
    this.modelName = 'gemini-2.5-flash';
    this.selectedToolIds = [];
    this.selectedMcpServerIds = [];
  }

  editAgent(agent: AgentDefinition): void {
    this.isEditing = true;
    this.editingAgentId = agent.id;
    this.agentName = agent.name;
    this.agentPurpose = agent.purpose;
    this.systemPrompt = agent.system_prompt;
    this.provider = agent.provider || 'google';
    this.baseUrl = agent.base_url || '';
    this.modelName = agent.model_name;
    this.selectedToolIds = [...(agent.tool_ids || [])];
    this.selectedMcpServerIds = [...(agent.mcp_server_ids || [])];
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  saveAgent(): void {
    if (!this.agentName.trim() || !this.agentPurpose.trim() || !this.systemPrompt.trim()) return;

    this.isSaving = true;
    const onDone = () => {
      this.isSaving = false;
      this.resetForm();
      this.loadAgents();
      this.loadTools();
      this.loadMcpServers();
    };

    if (this.isEditing && this.editingAgentId) {
      this.api.updateAgent(
        this.editingAgentId,
        this.agentName,
        this.agentPurpose,
        this.systemPrompt,
        this.modelName,
        this.selectedToolIds,
        this.selectedMcpServerIds,
        this.provider,
        this.baseUrl.trim() || undefined
      ).subscribe({
        next: (agent) => {
          this.toast.push(`Agent '${agent.name}' updated`, 'success');
          onDone();
        },
        error: (err) => {
          this.isSaving = false;
          this.toast.push(err.error?.detail || 'Error updating agent', 'error');
        }
      });
    } else {
      this.api.createAgent(
        this.agentName,
        this.agentPurpose,
        this.systemPrompt,
        this.modelName,
        this.selectedToolIds,
        this.selectedMcpServerIds,
        this.provider,
        this.baseUrl.trim() || undefined
      ).subscribe({
        next: (agent) => {
          this.toast.push(`Agent '${agent.name}' created`, 'success');
          onDone();
        },
        error: (err) => {
          this.isSaving = false;
          this.toast.push(err.error?.detail || 'Error creating agent', 'error');
        }
      });
    }
  }

  deleteAgent(agentId: string): void {
    if (!confirm('Delete this agent?')) return;
    this.api.deleteAgent(agentId).subscribe({
      next: () => {
        this.toast.push('Agent deleted', 'success');
        this.loadAgents();
        this.loadTools();
      },
      error: () => this.toast.push('Error deleting agent', 'error')
    });
  }

  boundToolNames(agent: AgentDefinition): string {
    if (!agent.tool_ids?.length) return 'None';
    return this.availableTools
      .filter((t) => agent.tool_ids!.includes(t.id))
      .map((t) => t.name)
      .join(', ') || `${agent.tool_ids.length} tool(s)`;
  }
}
