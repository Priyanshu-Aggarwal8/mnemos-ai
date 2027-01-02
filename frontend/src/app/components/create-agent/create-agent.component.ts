import { Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import {
  ApiService,
  AgentDefinition,
  AgentHook,
  AgentSkill,
  CustomTool,
  McpServer
} from '../../services/api.service';
import { AgentStreamService } from '../../services/agent-stream.service';
import { AuthService } from '../../services/auth.service';
import { ToastService } from '../../services/toast.service';

export type NodeKind = 'trigger' | 'agent' | 'rag' | 'skill' | 'tool' | 'mcp' | 'hook' | 'loop' | 'router';

export interface GraphNode {
  id: string;
  kind: NodeKind;
  type?: NodeKind;
  label: string;
  sub: string;
  x: number;
  y: number;
  refId?: string;
  config?: Record<string, any>;
}

export interface GraphEdge {
  id: string;
  from: string;
  to: string;
  source?: string;
  target?: string;
  condition?: string;
}

const NODE_W = 168;
const NODE_H = 70;

@Component({
  selector: 'app-create-agent',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './create-agent.component.html',
  styleUrl: './create-agent.component.scss'
})
export class CreateAgentComponent implements OnInit, OnDestroy {
  @ViewChild('canvasWrap') canvasWrap?: ElementRef<HTMLElement>;

  viewMode: 'canvas' | 'roster' = 'canvas';
  inspectorTab: 'node' | 'agent' = 'node';

  // Live rubber-band wire pointer coordinates (canvas-local)
  private wireCursorX = 0;
  private wireCursorY = 0;
  private isWireDragging = false;

  // Live Canvas Test Run state
  testRunPrompt = 'Hello, summarize your capabilities briefly.';
  testRunning = false;
  testTaskId: string | null = null;
  testOutput = '';
  nodeLiveStatus: Record<string, 'active' | 'done' | 'error'> = {};
  private streamSub?: Subscription;

  // Agent core fields
  agentName = '';
  agentPurpose = '';
  systemPrompt = 'You are a helpful local-first AI agent. Use attached tools, MCP servers, and documents when relevant.';
  provider = 'embedroute';
  baseUrl = '';
  modelName = 'Qwen2.5-0.5B-Instruct';
  selectedToolIds: string[] = [];
  selectedMcpServerIds: string[] = [];

  // Harness loop controls
  loopMode: 'react' | 'plan_execute' | 'reflect' = 'react';
  maxIterations = 8;
  maxToolCalls = 12;
  doomLoopThreshold = 2;

  isSaving = false;
  isEditing = false;
  editingAgentId: string | null = null;

  savedAgents: AgentDefinition[] = [];
  availableTools: CustomTool[] = [];
  availableMcpServers: McpServer[] = [];
  availableSkills: AgentSkill[] = [];
  availableHooks: AgentHook[] = [];

  // Visual graph state
  nodes: GraphNode[] = [];
  edges: GraphEdge[] = [];
  selectedNodeId: string | null = null;
  connectingFromId: string | null = null;

  private draggingNode: GraphNode | null = null;
  private dragOffsetX = 0;
  private dragOffsetY = 0;

  readonly palette: { kind: NodeKind; label: string; sub: string }[] = [
    { kind: 'agent', label: 'Agent Core', sub: 'Local LLM node' },
    { kind: 'rag', label: 'Hybrid RAG', sub: 'HNSW + BM25' },
    { kind: 'skill', label: 'Skill Pack', sub: 'Progressive MD' },
    { kind: 'tool', label: 'Python Tool', sub: 'AST sandbox' },
    { kind: 'mcp', label: 'MCP Server', sub: 'Remote HTTP' },
    { kind: 'hook', label: 'Hook Guard', sub: 'Policy / PII' },
    { kind: 'loop', label: 'Loop Guard', sub: 'Doom-loop cap' },
    { kind: 'router', label: 'Router', sub: 'Intent branch' }
  ];

  readonly providerOptions = [
    { id: 'embedroute', label: 'EmbedRoute Local GPU (Zero-CUDA)' },
    { id: 'ollama', label: 'Ollama Local (Open Source)' },
    { id: 'openai_compatible', label: 'Open-Source Endpoint (vLLM / llama.cpp / LM Studio)' }
  ];

  readonly modelsByProvider: Record<string, string[]> = {
    embedroute: ['Qwen2.5-0.5B-Instruct'],
    ollama: ['qwen2.5:1.5b', 'llama3.2:1b', 'llama3.2:3b', 'mistral:7b'],
    openai_compatible: ['default']
  };

  constructor(
    private api: ApiService,
    private toast: ToastService,
    private stream: AgentStreamService,
    private auth: AuthService
  ) {}

  ngOnInit(): void {
    this.initDefaultGraph();
    this.loadAgents();
    this.loadTools();
    this.loadMcpServers();
    this.loadSkillsAndHooks();
    this.streamSub = this.stream.messages$.subscribe((data) => this.handleTestStream(data));
  }

  ngOnDestroy(): void {
    this.streamSub?.unsubscribe();
    this.stream.disconnect();
  }

  get modelOptions(): string[] {
    return this.modelsByProvider[this.provider] || ['default'];
  }

  get selectedNode(): GraphNode | null {
    return this.nodes.find((n) => n.id === this.selectedNodeId) || null;
  }

  onProviderChange(): void {
    const options = this.modelOptions;
    if (options.length > 0 && !options.includes(this.modelName)) {
      this.modelName = options[0];
    }
    this.syncCoreNodeLabels();
  }

  initDefaultGraph(): void {
    this.nodes = [
      { id: 'n-trigger', kind: 'trigger', label: 'User Prompt', sub: 'Session input', x: 24, y: 195 },
      { id: 'n-hook', kind: 'hook', label: 'before_model', sub: 'PII / policy', x: 222, y: 95 },
      { id: 'n-rag', kind: 'rag', label: 'Hybrid RAG', sub: 'HNSW + BM25', x: 222, y: 285 },
      { id: 'n-agent', kind: 'agent', label: this.agentName || 'Agent Core', sub: `${this.provider} · ${this.modelName}`, x: 424, y: 195 },
      { id: 'n-loop', kind: 'loop', label: 'Loop Guard', sub: `${this.loopMode} · max ${this.maxIterations}`, x: 622, y: 195 }
    ];
    this.edges = [
      { id: 'e-1', from: 'n-trigger', to: 'n-hook' },
      { id: 'e-2', from: 'n-trigger', to: 'n-rag' },
      { id: 'e-3', from: 'n-hook', to: 'n-agent' },
      { id: 'e-4', from: 'n-rag', to: 'n-agent' },
      { id: 'e-5', from: 'n-agent', to: 'n-loop' }
    ];
    this.selectedNodeId = 'n-agent';
  }

  syncCoreNodeLabels(): void {
    const agentNode = this.nodes.find((n) => n.kind === 'agent');
    if (agentNode) {
      agentNode.label = this.agentName || 'Agent Core';
      agentNode.sub = `${this.provider} · ${this.modelName}`;
    }
    const loopNode = this.nodes.find((n) => n.kind === 'loop');
    if (loopNode) {
      loopNode.sub = `${this.loopMode} · max ${this.maxIterations}`;
    }
  }

  addNode(kind: NodeKind, label?: string, sub?: string, refId?: string): void {
    const id = `n-${kind}-${Date.now().toString(36).slice(-4)}`;
    const offset = (this.nodes.length % 5) * 32;
    const node: GraphNode = {
      id,
      kind,
      label: label || this.palette.find((p) => p.kind === kind)?.label || kind,
      sub: sub || this.palette.find((p) => p.kind === kind)?.sub || '',
      x: 340 + offset,
      y: 90 + offset,
      refId
    };
    this.nodes = [...this.nodes, node];
    const agentNode = this.nodes.find((n) => n.kind === 'agent' && n.id !== id);
    if (agentNode && ['tool', 'mcp', 'skill', 'rag'].includes(kind)) {
      this.edges = [...this.edges, { id: `e-${Date.now().toString(36)}`, from: id, to: agentNode.id }];
    }
    this.selectedNodeId = id;
  }

  removeNode(nodeId: string, event?: MouseEvent): void {
    event?.stopPropagation();
    if (nodeId === 'n-trigger') return;
    this.nodes = this.nodes.filter((n) => n.id !== nodeId);
    this.edges = this.edges.filter((e) => e.from !== nodeId && e.to !== nodeId);
    if (this.selectedNodeId === nodeId) {
      this.selectedNodeId = null;
      this.inspectorTab = 'agent';
    }
    if (this.connectingFromId === nodeId) this.connectingFromId = null;
  }

  removeEdge(edgeId: string, event?: MouseEvent): void {
    event?.stopPropagation();
    this.edges = this.edges.filter((e) => e.id !== edgeId);
  }

  private canvasPoint(event: MouseEvent): { x: number; y: number } {
    const wrap = this.canvasWrap?.nativeElement;
    if (!wrap) return { x: event.clientX, y: event.clientY };
    const rect = wrap.getBoundingClientRect();
    return {
      x: event.clientX - rect.left + wrap.scrollLeft,
      y: event.clientY - rect.top + wrap.scrollTop
    };
  }

  startConnect(nodeId: string, event: MouseEvent): void {
    event.stopPropagation();
    event.preventDefault();
    this.connectingFromId = nodeId;
    this.isWireDragging = true;
    const pt = this.canvasPoint(event);
    this.wireCursorX = pt.x;
    this.wireCursorY = pt.y;
  }

  onOutPortClick(nodeId: string, event: MouseEvent): void {
    event.stopPropagation();
    // Keep wire armed for click-then-click workflow if not already finishing
    if (!this.connectingFromId) {
      this.connectingFromId = nodeId;
      const node = this.nodes.find((n) => n.id === nodeId);
      if (node) {
        this.wireCursorX = node.x + NODE_W + 40;
        this.wireCursorY = node.y + NODE_H / 2;
      }
    }
  }

  cancelConnect(): void {
    this.connectingFromId = null;
    this.isWireDragging = false;
  }

  onNodeClick(node: GraphNode, event: MouseEvent): void {
    event.stopPropagation();
    if (this.connectingFromId && this.connectingFromId !== node.id) {
      this.finishConnect(node.id, event);
      return;
    }
    this.selectedNodeId = node.id;
    this.inspectorTab = 'node';
  }

  finishConnect(targetId: string, event: MouseEvent): void {
    if (!this.connectingFromId) {
      // Do NOT stopPropagation when simply releasing a node drag!
      this.draggingNode = null;
      this.isWireDragging = false;
      return;
    }
    event.stopPropagation();
    if (this.connectingFromId === targetId) {
      this.draggingNode = null;
      this.isWireDragging = false;
      return;
    }
    const exists = this.edges.some((e) => e.from === this.connectingFromId && e.to === targetId);
    if (!exists) {
      this.edges = [
        ...this.edges,
        {
          id: `e-${Date.now().toString(36)}`,
          from: this.connectingFromId,
          to: targetId,
          source: this.connectingFromId,
          target: targetId
        }
      ];
      this.toast.push(`Connected ${this.nodeLabelById(this.connectingFromId)} → ${this.nodeLabelById(targetId)}`, 'success');
    }
    this.connectingFromId = null;
    this.isWireDragging = false;
    this.draggingNode = null;
  }

  startDrag(node: GraphNode, event: MouseEvent): void {
    if ((event.target as HTMLElement).closest('.g-port, .g-del')) return;
    event.stopPropagation();
    if (this.connectingFromId && this.connectingFromId !== node.id) {
      return;
    }
    const pt = this.canvasPoint(event);
    this.draggingNode = node;
    this.selectedNodeId = node.id;
    this.inspectorTab = 'node';
    this.dragOffsetX = pt.x - node.x;
    this.dragOffsetY = pt.y - node.y;
  }

  onCanvasMouseMove(event: MouseEvent): void {
    if (this.connectingFromId) {
      const pt = this.canvasPoint(event);
      this.wireCursorX = pt.x;
      this.wireCursorY = pt.y;
    }
  }

  onCanvasMouseUp(): void {
    if (this.isWireDragging) {
      // Allow clicking target node after releasing if dropped on empty canvas
      this.isWireDragging = false;
    }
  }

  @HostListener('window:mousemove', ['$event'])
  onWindowMouseMove(event: MouseEvent): void {
    if (!this.draggingNode) return;
    // Safety net: if left mouse button is no longer held, release the node immediately
    if (event.buttons === 0) {
      this.draggingNode = null;
      return;
    }
    const pt = this.canvasPoint(event);
    this.draggingNode.x = Math.max(12, Math.round(pt.x - this.dragOffsetX));
    this.draggingNode.y = Math.max(12, Math.round(pt.y - this.dragOffsetY));
  }

  @HostListener('window:mouseup')
  onWindowMouseUp(): void {
    this.draggingNode = null;
    this.isWireDragging = false;
  }

  @HostListener('window:blur')
  onWindowBlur(): void {
    this.draggingNode = null;
    this.isWireDragging = false;
  }

  @HostListener('document:keydown.escape')
  onEscapeKey(): void {
    if (this.connectingFromId) this.cancelConnect();
  }

  get tempWirePath(): string {
    if (!this.connectingFromId) return '';
    const a = this.nodes.find((n) => n.id === this.connectingFromId);
    if (!a) return '';
    const x1 = a.x + NODE_W;
    const y1 = a.y + NODE_H / 2;
    const x2 = this.wireCursorX;
    const y2 = this.wireCursorY;
    const dx = Math.max(40, Math.abs(x2 - x1) * 0.45);
    return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
  }

  edgeMid(edge: GraphEdge): { x: number; y: number } {
    const a = this.nodes.find((n) => n.id === edge.from);
    const b = this.nodes.find((n) => n.id === edge.to);
    if (!a || !b) return { x: 0, y: 0 };
    return { x: (a.x + NODE_W + b.x) / 2, y: (a.y + b.y + NODE_H) / 2 };
  }

  edgesForNode(nodeId: string): GraphEdge[] {
    return this.edges.filter((e) => e.from === nodeId || e.to === nodeId);
  }

  nodeLabelById(id: string): string {
    return this.nodes.find((n) => n.id === id)?.label || id;
  }

  nodeConfigVal(node: GraphNode, key: string, fallback: any): any {
    return node.config?.[key] ?? fallback;
  }

  setNodeConfig(node: GraphNode, key: string, val: any): void {
    node.config = { ...(node.config || {}), [key]: val };
    if (key === 'event') node.sub = String(val);
    if (key === 'top_k') node.sub = `top_k=${val}`;
    if (key === 'condition') node.sub = val ? `if: ${val}` : 'Intent branch';
  }

  bindNodeTool(node: GraphNode, toolId: string): void {
    const tool = this.availableTools.find((t) => t.id === toolId);
    if (!tool) return;
    const duplicate = this.nodes.some((n) => n.id !== node.id && n.kind === 'tool' && n.refId === toolId);
    if (duplicate) {
      this.toast.push(`'${tool.name}' is already bound on another node.`, 'info');
    }
    node.label = tool.name;
    node.sub = tool.runtime || 'cpu_sandbox';
    if (!this.selectedToolIds.includes(tool.id)) {
      this.selectedToolIds = [...this.selectedToolIds, tool.id];
    }
  }

  bindNodeMcp(node: GraphNode, serverId: string): void {
    const srv = this.availableMcpServers.find((s) => s.id === serverId);
    if (srv) {
      node.label = srv.name;
      node.sub = `${srv.discovered_tools.length} tool(s)`;
      if (!this.selectedMcpServerIds.includes(srv.id)) {
        this.selectedMcpServerIds = [...this.selectedMcpServerIds, srv.id];
      }
    }
  }

  bindNodeSkill(node: GraphNode, skillId: string): void {
    const sk = this.availableSkills.find((s) => s.id === skillId);
    node.label = sk ? sk.name : 'Skill Pack';
    node.sub = sk ? (sk.trigger_keywords || 'Progressive MD') : 'Auto-match all';
  }

  autoLayout(): void {
    const isPostHook = (n: GraphNode): boolean =>
      n.kind === 'hook' && ['after_model', 'after_agent'].includes(String(n.config?.['event'] || ''));

    const col0 = this.nodes.filter((n) => n.kind === 'trigger');
    const col1 = this.nodes.filter(
      (n) => ['skill', 'rag', 'tool', 'mcp', 'router'].includes(n.kind) || (n.kind === 'hook' && !isPostHook(n))
    );
    const col2 = this.nodes.filter((n) => n.kind === 'agent');
    const col3 = this.nodes.filter((n) => n.kind === 'loop' || isPostHook(n));

    [col0, col1, col2, col3].forEach((colNodes, colIdx) => {
      colNodes.forEach((n, rowIdx) => {
        n.x = 24 + colIdx * 204;
        n.y = 60 + rowIdx * 98;
      });
    });
  }

  edgePath(edge: GraphEdge): string {
    const a = this.nodes.find((n) => n.id === edge.from);
    const b = this.nodes.find((n) => n.id === edge.to);
    if (!a || !b) return '';
    // Smart curve direction: support backward/vertical wiring cleanly!
    const backward = b.x < a.x + 20;
    const x1 = backward ? a.x : a.x + NODE_W;
    const y1 = a.y + NODE_H / 2;
    const x2 = backward ? b.x + NODE_W : b.x;
    const y2 = b.y + NODE_H / 2;
    const dx = Math.max(48, Math.abs(x2 - x1) * 0.45);
    const c1x = backward ? x1 - dx : x1 + dx;
    const c2x = backward ? x2 + dx : x2 - dx;
    return `M ${x1} ${y1} C ${c1x} ${y1}, ${c2x} ${y2}, ${x2} ${y2}`;
  }

  loadAgents(): void {
    this.api.getAgents().subscribe({
      next: (agents) => (this.savedAgents = agents || []),
      error: (err) => console.error('Failed to load agents', err)
    });
  }

  loadTools(): void {
    this.api.getCustomTools().subscribe({
      next: (tools) => (this.availableTools = tools || [])
    });
  }

  loadMcpServers(): void {
    this.api.getMcpServers().subscribe({
      next: (servers) => (this.availableMcpServers = servers || [])
    });
  }

  loadSkillsAndHooks(): void {
    this.api.getSkills().subscribe({
      next: (s) => (this.availableSkills = s || [])
    });
    this.api.getHooks().subscribe({
      next: (h) => (this.availableHooks = h || [])
    });
  }

  isToolSelected(toolId: string): boolean {
    return this.selectedToolIds.includes(toolId);
  }

  toggleTool(toolId: string): void {
    if (this.isToolSelected(toolId)) {
      this.selectedToolIds = this.selectedToolIds.filter((id) => id !== toolId);
    } else {
      this.selectedToolIds = [...this.selectedToolIds, toolId];
      const tool = this.availableTools.find((t) => t.id === toolId);
      if (tool && !this.nodes.some((n) => n.refId === toolId)) {
        this.addNode('tool', tool.name, tool.runtime || 'cpu_sandbox', tool.id);
      }
    }
  }

  isMcpSelected(serverId: string): boolean {
    return this.selectedMcpServerIds.includes(serverId);
  }

  toggleMcpServer(serverId: string): void {
    if (this.isMcpSelected(serverId)) {
      this.selectedMcpServerIds = this.selectedMcpServerIds.filter((id) => id !== serverId);
    } else {
      this.selectedMcpServerIds = [...this.selectedMcpServerIds, serverId];
      const srv = this.availableMcpServers.find((s) => s.id === serverId);
      if (srv && !this.nodes.some((n) => n.refId === serverId)) {
        this.addNode('mcp', srv.name, `${srv.discovered_tools.length} tool(s)`, srv.id);
      }
    }
  }

  resetForm(): void {
    this.isEditing = false;
    this.editingAgentId = null;
    this.agentName = '';
    this.agentPurpose = '';
    this.systemPrompt = 'You are a helpful local-first AI agent. Use attached tools, MCP servers, and documents when relevant.';
    this.provider = 'embedroute';
    this.baseUrl = '';
    this.modelName = 'Qwen2.5-0.5B-Instruct';
    this.loopMode = 'react';
    this.maxIterations = 8;
    this.maxToolCalls = 12;
    this.doomLoopThreshold = 2;
    this.selectedToolIds = [];
    this.selectedMcpServerIds = [];
    this.initDefaultGraph();
    this.viewMode = 'canvas';
  }

  editAgent(agent: AgentDefinition): void {
    this.isEditing = true;
    this.editingAgentId = agent.id;
    this.agentName = agent.name;
    this.agentPurpose = agent.purpose;
    this.systemPrompt = agent.system_prompt;
    this.provider = agent.provider || 'embedroute';
    this.baseUrl = agent.base_url || '';
    this.modelName = agent.model_name;
    this.selectedToolIds = [...(agent.tool_ids || [])];
    this.selectedMcpServerIds = [...(agent.mcp_server_ids || [])];

    try {
      const cfg = agent.harness_config_json ? JSON.parse(agent.harness_config_json) : {};
      this.loopMode = cfg.loop_mode || 'react';
      this.maxIterations = Number(cfg.max_iterations || 8);
      this.maxToolCalls = Number(cfg.max_tool_calls || 12);
      this.doomLoopThreshold = Number(cfg.doom_loop_threshold || 2);
    } catch {
      this.loopMode = 'react';
    }

    if (agent.graph_json) {
      try {
        const parsed = JSON.parse(agent.graph_json);
        if (Array.isArray(parsed.nodes) && Array.isArray(parsed.edges)) {
          this.nodes = parsed.nodes;
          this.edges = parsed.edges;
          this.selectedNodeId = this.nodes.find((n) => n.kind === 'agent')?.id || null;
        } else {
          this.initDefaultGraph();
        }
      } catch {
        this.initDefaultGraph();
      }
    } else {
      this.initDefaultGraph();
    }
    this.viewMode = 'canvas';
  }

  saveAgent(): void {
    if (!this.agentName.trim() || !this.agentPurpose.trim() || !this.systemPrompt.trim()) {
      this.toast.push('Fill Agent Name, Purpose, and System Prompt', 'error');
      return;
    }
    this.syncCoreNodeLabels();
    const normalizedNodes = this.nodes.map((n) => ({
      ...n,
      type: n.kind,
      config: n.kind === 'loop'
        ? { ...(n.config || {}), loop_mode: this.loopMode, max_iterations: Number(this.maxIterations), max_tool_calls: Number(this.maxToolCalls), doom_loop_threshold: Number(this.doomLoopThreshold) }
        : (n.config || {})
    }));
    const normalizedEdges = this.edges.map((e) => ({
      ...e,
      source: e.from,
      target: e.to
    }));
    const graphJson = JSON.stringify({ version: 2, nodes: normalizedNodes, edges: normalizedEdges });
    const harnessConfigJson = JSON.stringify({
      loop_mode: this.loopMode,
      max_iterations: Number(this.maxIterations),
      max_tool_calls: Number(this.maxToolCalls),
      doom_loop_threshold: Number(this.doomLoopThreshold)
    });

    this.isSaving = true;
    const onDone = () => {
      this.isSaving = false;
      this.loadAgents();
    };

    if (this.isEditing && this.editingAgentId) {
      this.api
        .updateAgent(
          this.editingAgentId,
          this.agentName,
          this.agentPurpose,
          this.systemPrompt,
          this.modelName,
          this.selectedToolIds,
          this.selectedMcpServerIds,
          this.provider,
          this.baseUrl.trim() || undefined,
          graphJson,
          harnessConfigJson
        )
        .subscribe({
          next: (agent) => {
            this.toast.push(`Saved '${agent.name}' graph`, 'success');
            onDone();
          },
          error: (err) => {
            this.isSaving = false;
            this.toast.push(err.error?.detail || 'Error updating agent', 'error');
          }
        });
    } else {
      this.api
        .createAgent(
          this.agentName,
          this.agentPurpose,
          this.systemPrompt,
          this.modelName,
          this.selectedToolIds,
          this.selectedMcpServerIds,
          this.provider,
          this.baseUrl.trim() || undefined,
          graphJson,
          harnessConfigJson
        )
        .subscribe({
          next: (agent) => {
            this.editingAgentId = agent.id;
            this.isEditing = true;
            this.toast.push(`Created '${agent.name}'`, 'success');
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
        if (this.editingAgentId === agentId) this.resetForm();
        this.loadAgents();
      },
      error: () => this.toast.push('Error deleting agent', 'error')
    });
  }

  boundToolNames(agent: AgentDefinition): string {
    if (!agent.tool_ids?.length) return 'None';
    return (
      this.availableTools
        .filter((t) => agent.tool_ids!.includes(t.id))
        .map((t) => t.name)
        .join(', ') || `${agent.tool_ids.length} tool(s)`
    );
  }

  exportCurrentPack(): void {
    if (!this.editingAgentId) return;
    this.api.exportAgentPack(this.editingAgentId).subscribe({
      next: (pack) => {
        const blob = new Blob([JSON.stringify(pack, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${(this.agentName || 'agent').toLowerCase().replace(/[^a-z0-9]+/g, '-')}.mnemos-pack.json`;
        a.click();
        URL.revokeObjectURL(url);
        this.toast.push('Exported mnemos-pack.json', 'success');
      },
      error: () => this.toast.push('Export failed', 'error')
    });
  }

  onImportPack(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      try {
        const parsed = JSON.parse(String(reader.result || '{}'));
        this.api.importAgentPack(parsed).subscribe({
          next: (agent) => {
            this.toast.push(`Imported '${agent.name}'`, 'success');
            this.loadAgents();
            this.editAgent(agent);
          },
          error: (err) => this.toast.push(err.error?.detail || 'Import failed', 'error')
        });
      } catch {
        this.toast.push('Invalid JSON pack file', 'error');
      } finally {
        input.value = '';
      }
    };
    reader.readAsText(file);
  }

  runGraphTest(): void {
    const orgId = this.auth.getOrgId();
    if (!orgId || !this.editingAgentId || !this.testRunPrompt.trim()) {
      this.toast.push('Save the agent first before running a live test.', 'error');
      return;
    }
    this.nodeLiveStatus = {};
    this.testOutput = 'Running…';
    this.testRunning = true;
    const triggerNode = this.nodes.find((n) => n.kind === 'trigger');
    if (triggerNode) this.nodeLiveStatus[triggerNode.id] = 'done';

    const sessionId = `canvas-test-${Date.now()}`;
    this.api.runAgent(orgId, this.editingAgentId, sessionId, this.testRunPrompt.trim()).subscribe({
      next: (res) => {
        this.testTaskId = res.task_id;
        this.stream.connect(res.task_id, res.ws_ticket);
      },
      error: (err) => {
        this.testRunning = false;
        this.testOutput = err.error?.detail || 'Could not start test run.';
      }
    });
  }

  stopGraphTest(): void {
    if (!this.testTaskId) return;
    this.api.cancelAgentTask(this.testTaskId).subscribe({
      next: () => this.toast.push('Cancellation requested', 'info')
    });
  }

  private handleTestStream(data: any): void {
    if (!this.testRunning && data.status !== 'node') return;
    if (data.status === 'processing' && data.step === 'node' && data.node_id) {
      this.nodeLiveStatus = { ...this.nodeLiveStatus, [data.node_id]: data.node_status || 'active' };
    } else if (data.status === 'token' && typeof data.delta === 'string') {
      this.testOutput = this.testOutput === 'Running…' ? data.delta : this.testOutput + data.delta;
    } else if (data.status === 'completed') {
      this.testRunning = false;
      this.testTaskId = null;
      this.testOutput = data.result || 'Completed.';
      const loopNode = this.nodes.find((n) => n.kind === 'loop');
      if (loopNode) this.nodeLiveStatus = { ...this.nodeLiveStatus, [loopNode.id]: 'done' };
      this.stream.disconnect();
    } else if (data.status === 'cancelled' || data.status === 'failed' || data.status === 'error') {
      this.testRunning = false;
      this.testTaskId = null;
      this.testOutput = data.result || data.error || data.message || data.status;
      this.stream.disconnect();
    }
  }
}
