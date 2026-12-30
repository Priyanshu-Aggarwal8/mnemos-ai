import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { ApiService, McpRegistryServer, McpServer } from '../../services/api.service';
import { ToastService } from '../../services/toast.service';

@Component({
  selector: 'app-mcp-hub',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './mcp-hub.component.html',
  styleUrl: './mcp-hub.component.scss'
})
export class McpHubComponent implements OnInit {
  activeTab: 'directory' | 'registered' | 'custom' = 'directory';

  // Official MCP Registry Discovery
  registryQuery = '';
  registryServers: McpRegistryServer[] = [];
  registryLoading = false;
  registryError = '';
  nextCursor: string | null = null;
  installingUrl: string | null = null;

  readonly quickFilters = ['github', 'search', 'postgres', 'docs', 'weather', 'slack'];

  // Org Registered Servers
  mcpServers: McpServer[] = [];
  discoveringMcpId: string | null = null;

  // Interactive MCP Tool Tester
  testingServerId: string | null = null;
  testingToolName = '';
  testingArgsJson = '{}';
  testingRunning = false;
  testingOutput: string | null = null;
  testingError = '';

  // Manual Registration
  mcpName = '';
  mcpEndpointUrl = '';
  mcpAuthHeader = '';
  mcpRequiresApproval = true;
  isSavingMcp = false;

  constructor(private api: ApiService, private toast: ToastService) {}

  ngOnInit(): void {
    this.loadMcpServers();
    this.searchRegistry();
  }

  get activeServerCount(): number {
    return this.mcpServers.filter((s) => s.status === 'active').length;
  }

  get totalDiscoveredTools(): number {
    return this.mcpServers.reduce((acc, s) => acc + (s.discovered_tools?.length || 0), 0);
  }

  loadMcpServers(): void {
    this.api.getMcpServers().subscribe({
      next: (servers) => (this.mcpServers = servers || []),
      error: (err) => console.error('Failed to load MCP servers', err)
    });
  }

  searchRegistry(cursor: string = ''): void {
    this.registryLoading = true;
    this.registryError = '';
    this.api.getMcpRegistry(this.registryQuery, 48, cursor).subscribe({
      next: (res) => {
        this.registryLoading = false;
        const incoming = res.servers || [];
        if (cursor) {
          const seen = new Set(this.registryServers.map((s) => s.name));
          this.registryServers = [
            ...this.registryServers,
            ...incoming.filter((s) => !seen.has(s.name))
          ];
        } else {
          this.registryServers = incoming;
        }
        this.nextCursor = res.next_cursor || null;
      },
      error: (err) => {
        this.registryLoading = false;
        this.registryError = err.error?.detail || 'Could not reach the official MCP Registry.';
      }
    });
  }

  applyQuickFilter(term: string): void {
    this.registryQuery = term;
    this.searchRegistry();
  }

  isInstalled(endpointUrl: string): boolean {
    return this.mcpServers.some((s) => (s.endpoint_url || '').toLowerCase() === endpointUrl.toLowerCase());
  }

  installFromRegistry(entry: McpRegistryServer): void {
    if (this.installingUrl || this.isInstalled(entry.endpoint_url)) return;
    this.installingUrl = entry.endpoint_url;
    this.api
      .createMcpServer({
        name: entry.title || entry.name,
        transport: 'http',
        endpoint_url: entry.endpoint_url,
        requires_approval: true
      })
      .subscribe({
        next: (created) => {
          this.installingUrl = null;
          this.toast.push(`Registered ${created.name}`, 'success');
          this.loadMcpServers();
        },
        error: (err) => {
          this.installingUrl = null;
          this.toast.push(err.error?.detail || 'Could not register server', 'error');
        }
      });
  }

  addMcpServer(): void {
    if (!this.mcpName.trim() || !this.mcpEndpointUrl.trim()) return;
    this.isSavingMcp = true;
    this.api
      .createMcpServer({
        name: this.mcpName.trim(),
        transport: 'http',
        endpoint_url: this.mcpEndpointUrl.trim(),
        auth_header: this.mcpAuthHeader.trim() || undefined,
        requires_approval: this.mcpRequiresApproval
      })
      .subscribe({
        next: () => {
          this.isSavingMcp = false;
          this.mcpName = '';
          this.mcpEndpointUrl = '';
          this.mcpAuthHeader = '';
          this.mcpRequiresApproval = true;
          this.toast.push('MCP server registered', 'success');
          this.loadMcpServers();
          this.activeTab = 'registered';
        },
        error: (err) => {
          this.isSavingMcp = false;
          this.toast.push(err.error?.detail || 'Failed to register MCP server', 'error');
        }
      });
  }

  discoverMcp(server: McpServer): void {
    this.discoveringMcpId = server.id;
    this.api.discoverMcpServer(server.id).subscribe({
      next: (updated) => {
        this.discoveringMcpId = null;
        this.loadMcpServers();
        if (updated.status === 'active') {
          this.toast.push(`Discovered ${updated.discovered_tools.length} tool(s)`, 'success');
        } else {
          this.toast.push(updated.last_error || 'MCP discovery failed', 'error');
        }
      },
      error: (err) => {
        this.discoveringMcpId = null;
        this.toast.push(err.error?.detail || 'MCP discovery failed', 'error');
      }
    });
  }

  deleteMcp(server: McpServer): void {
    this.api.deleteMcpServer(server.id).subscribe({
      next: () => {
        this.toast.push('MCP server deleted', 'success');
        this.loadMcpServers();
      },
      error: (err) => {
        this.toast.push(err.error?.detail || 'Could not delete MCP server', 'error');
      }
    });
  }

  openToolTester(server: McpServer, tool: string | { name?: string }): void {
    const toolName = typeof tool === 'string' ? tool : (tool?.name || '');
    this.testingServerId = server.id;
    this.testingToolName = toolName;
    this.testingOutput = null;
    this.testingError = '';
    const spec = server.discovered_tools?.find((t) => (typeof t === 'string' ? t : t.name) === toolName);
    const props = spec?.inputSchema?.['properties'];
    if (props && typeof props === 'object' && Object.keys(props).length > 0) {
      const sample: Record<string, any> = {};
      for (const k of Object.keys(props)) sample[k] = '';
      this.testingArgsJson = JSON.stringify(sample, null, 2);
    } else {
      this.testingArgsJson = '{}';
    }
  }

  closeToolTester(): void {
    this.testingServerId = null;
    this.testingToolName = '';
    this.testingOutput = null;
    this.testingError = '';
  }

  runToolTest(server: McpServer): void {
    let parsed: Record<string, any> = {};
    try {
      parsed = JSON.parse(this.testingArgsJson || '{}');
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        this.testingError = 'Arguments must be a JSON object.';
        return;
      }
    } catch {
      this.testingError = 'Invalid JSON arguments.';
      return;
    }
    this.testingError = '';
    this.testingOutput = null;
    this.testingRunning = true;
    this.api.callMcpTool(server.id, this.testingToolName, parsed).subscribe({
      next: (res) => {
        this.testingRunning = false;
        this.testingOutput = typeof res.output === 'string' ? res.output : JSON.stringify(res.output, null, 2);
      },
      error: (err) => {
        this.testingRunning = false;
        this.testingError = err.error?.detail || 'Tool call failed.';
      }
    });
  }
}
