import { Component, ElementRef, HostListener, OnDestroy, OnInit, SecurityContext, ViewChild } from '@angular/core';
import { animate, stagger } from 'animejs';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { NavigationEnd, Router, RouterLink } from '@angular/router';
import { filter } from 'rxjs/operators';
import { ApiService, AgentDefinition, ChatSessionSummary, CustomTool, ToolApprovalRequest } from '../../services/api.service';
import { AgentStreamService } from '../../services/agent-stream.service';
import { AuthService } from '../../services/auth.service';
import { BrandMarkComponent } from '../brand-mark/brand-mark.component';
import { Subscription } from 'rxjs';
import { v4 as uuidv4 } from 'uuid';
import { DomSanitizer } from '@angular/platform-browser';

interface ChatCitation {
  chunk_id: string;
  filename: string;
  score: number;
}

interface ChatMessage {
  role: 'user' | 'agent' | 'system';
  content: string;
  isStreaming?: boolean;
  citations?: ChatCitation[];
  runId?: string;
}

interface WorkspaceLayout {
  leftWidth: number;
  rightWidth: number;
  leftCollapsed: boolean;
  rightCollapsed: boolean;
}

interface PipelineStep {
  id: 'route' | 'rag' | 'llm' | 'tool' | 'done';
  label: string;
  state: 'idle' | 'active' | 'complete' | 'error';
}

const AGENT_SPECTRUM = ['#5865F2', '#4752C4', '#5865F2', '#23A55A'];
const LAYOUT_STORAGE_KEY = 'workspace_panel_layout_v1';
const COLLAPSED_STRIP_WIDTH = 28;
const LEFT_MIN = 200;
const LEFT_MAX = 520;
const LEFT_DEFAULT = 320;
const RIGHT_MIN = 180;
const RIGHT_MAX = 440;
const RIGHT_DEFAULT = 256;

@Component({
  selector: 'app-agent-workspace',
  standalone: true,
  imports: [CommonModule, FormsModule, BrandMarkComponent, RouterLink],
  templateUrl: './agent-workspace.component.html',
  styleUrl: './agent-workspace.component.scss'
})
export class AgentWorkspaceComponent implements OnInit, OnDestroy {
  @ViewChild('sessionScroll') sessionScroll?: ElementRef<HTMLElement>;

  selectedAgentId: string = '';
  sessionId: string = '';
  orgId: string | null = null;
  documents: any[] = [];
  customTools: CustomTool[] = [];
  agents: AgentDefinition[] = [];
  savedChats: any[] = [];
  sessions: ChatSessionSummary[] = [];
  currentRunId: string | null = null;

  documentsPanelOpen = true;
  savedChatsPanelOpen = true;
  savedSnapshotsOpen = true;
  toolsPanelOpen = true;
  showSpecDrawer = false;
  sidebarMode: 'workspace' | 'registry' = 'workspace';
  agentSearch = '';
  agentSwitchPulse = false;
  lastExecutionStatus: 'idle' | 'running' | 'approval' | 'done' | 'error' = 'idle';
  traceSteps: PipelineStep[] = [
    { id: 'route', label: 'ROUTE', state: 'idle' },
    { id: 'rag', label: 'RAG', state: 'idle' },
    { id: 'llm', label: 'LLM', state: 'idle' },
    { id: 'tool', label: 'TOOL', state: 'idle' },
    { id: 'done', label: 'DONE', state: 'idle' }
  ];

  leftWidth = LEFT_DEFAULT;
  rightWidth = RIGHT_DEFAULT;
  leftCollapsed = false;
  rightCollapsed = false;
  isDragging = false;

  private leftWidthBeforeCollapse = LEFT_DEFAULT;
  private rightWidthBeforeCollapse = RIGHT_DEFAULT;
  activeDragSide: 'left' | 'right' | null = null;
  private dragStartX = 0;
  private dragStartWidth = 0;

  prompt: string = '';
  isExecuting: boolean = false;
  activeTaskId: string | null = null;
  private hasStreamedToken = false;
  chatHistory: ChatMessage[] = [];
  errorMessage: string = '';
  pendingApproval: ToolApprovalRequest | null = null;
  isSubmittingApproval = false;

  private streamSub!: Subscription;
  private orgIdSub!: Subscription;
  private routerSub!: Subscription;

  constructor(
    private api: ApiService,
    private stream: AgentStreamService,
    private auth: AuthService,
    private router: Router
    ,private sanitizer: DomSanitizer
  ) {
    this.loadLayout();
  }

  get collapsedStripWidth(): number {
    return COLLAPSED_STRIP_WIDTH;
  }

  get leftShellWidth(): number {
    return this.leftCollapsed ? COLLAPSED_STRIP_WIDTH : this.leftWidth;
  }

  get rightShellWidth(): number {
    return this.rightCollapsed ? COLLAPSED_STRIP_WIDTH : this.rightWidth;
  }

  get panelTransition(): string {
    return this.isDragging ? 'none' : 'width 0.22s cubic-bezier(0.4, 0, 0.2, 1)';
  }

  get canChat(): boolean {
    return !!this.sessionId.trim() && !!this.selectedAgentId && !!this.orgId;
  }

  get selectedAgent(): AgentDefinition | undefined {
    return this.agents.find((a) => a.id === this.selectedAgentId);
  }

  get filteredAgents(): AgentDefinition[] {
    const q = this.agentSearch.trim().toLowerCase();
    if (!q) return this.agents;
    return this.agents.filter(
      (a) =>
        a.name.toLowerCase().includes(q) ||
        a.purpose.toLowerCase().includes(q) ||
        (a.model_name || '').toLowerCase().includes(q)
    );
  }

  get selectedAgentBoundToolNames(): string[] {
    const ids = this.selectedAgent?.tool_ids || [];
    return this.customTools.filter((t) => ids.includes(t.id)).map((t) => t.name);
  }

  get selectedAgentAccent(): string {
    return this.selectedAgent ? this.getAgentAccent(this.selectedAgent) : '#5865F2';
  }

  get selectedAgentMcpCount(): number {
    return this.selectedAgent?.mcp_server_ids?.length || 0;
  }

  get liveStatusLabel(): string {
    switch (this.lastExecutionStatus) {
      case 'running': return 'RUNNING';
      case 'approval': return 'APPROVAL';
      case 'done': return 'DONE';
      case 'error': return 'ERROR';
      default: return 'READY';
    }
  }

  get hasConversationTurns(): boolean {
    return this.chatHistory.some((m) => m.role === 'user' || m.role === 'agent');
  }

  get agentInitials(): string {
    const name = this.selectedAgent?.name || 'Agent';
    const parts = name.trim().split(/\s+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return name.slice(0, 2).toUpperCase();
  }

  get starterPrompts(): string[] {
    const docsHint = this.documents.length > 0
      ? `Summarize ${this.documents[0].filename}`
      : 'What can you help me do in this workspace?';
    const toolHint = this.selectedAgentBoundToolNames.length > 0
      ? `Use ${this.selectedAgentBoundToolNames[0]} on a sample input`
      : 'List the tools and MCP servers attached to this session';
    return [
      docsHint,
      toolHint,
      'Give me a concise overview of your system instructions'
    ];
  }

  newSession(): void {
    this.sessionId = uuidv4();
    if (this.orgId && this.selectedAgentId) {
      localStorage.setItem(`session_${this.orgId}_${this.selectedAgentId}`, this.sessionId);
      this.api.createSession(this.sessionId, this.selectedAgentId, 'New Session').subscribe({
        next: () => this.loadSavedChats(),
        error: () => {}
      });
    }
    this.chatHistory = [
      {
        role: 'system',
        content: this.selectedAgent
          ? `New session started · ${this.selectedAgent.name} (${this.selectedAgent.model_name})`
          : 'New session started.'
      }
    ];
    this.resetTrace();
    this.lastExecutionStatus = 'idle';
    this.pendingApproval = null;
    this.isExecuting = false;
  }

  sendStarterPrompt(text: string): void {
    this.prompt = text;
    this.submitPrompt();
  }

  onComposerKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.submitPrompt();
    }
  }

  copyMessage(content: string): void {
    navigator.clipboard?.writeText(content || '').catch(() => {});
  }

  private scrollToBottom(): void {
    setTimeout(() => {
      const el = this.sessionScroll?.nativeElement;
      if (el) el.scrollTop = el.scrollHeight;
    }, 30);
  }

  getAgentAccent(agent: AgentDefinition): string {
    const idx = this.agents.findIndex((a) => a.id === agent.id);
    if (idx < 0) return AGENT_SPECTRUM[0];
    return AGENT_SPECTRUM[idx % AGENT_SPECTRUM.length];
  }

  hasGpuTool(agent: AgentDefinition): boolean {
    const ids = agent.tool_ids || [];
    return this.customTools.some((t) => ids.includes(t.id) && t.runtime === 'gpu_worker');
  }

  private resetTrace(): void {
    this.traceSteps = this.traceSteps.map((s) => ({ ...s, state: 'idle' }));
  }

  private setTraceStep(activeId: PipelineStep['id'], mode: 'active' | 'complete' | 'error' = 'active'): void {
    const order: PipelineStep['id'][] = ['route', 'rag', 'llm', 'tool', 'done'];
    const targetIdx = order.indexOf(activeId);
    this.traceSteps = this.traceSteps.map((s, idx) => {
      if (idx < targetIdx) return { ...s, state: 'complete' };
      if (idx === targetIdx) return { ...s, state: mode };
      return { ...s, state: mode === 'complete' ? 'complete' : 'idle' };
    });
  }

  isToolBoundToSelectedAgent(toolId: string): boolean {
    const agent = this.selectedAgent;
    return !!agent?.tool_ids?.includes(toolId);
  }

  ngOnInit() {
    this.applyResponsivePanels();
    this.orgIdSub = this.auth.orgId$.subscribe({
      next: (orgId) => {
        this.orgId = orgId;
        if (!orgId) {
          this.errorMessage = 'Not assigned to an organization. Configure in Settings.';
        } else {
          this.errorMessage = '';
        }

        const storageKey = `session_${orgId || 'global'}_${this.selectedAgentId || 'default'}`;
        const stored = localStorage.getItem(storageKey);
        if (stored) {
          this.sessionId = stored;
        } else if (!this.sessionId) {
          this.sessionId = uuidv4();
          localStorage.setItem(storageKey, this.sessionId);
        }

        if (orgId) {
          this.api.getDocuments(orgId).subscribe({
            next: (docs: any[]) => {
              this.documents = docs || [];
            },
            error: () => {
              this.documents = [];
            }
          });

          this.loadSavedChats();

          this.api.getCustomTools(orgId).subscribe({
            next: (tools) => {
              this.customTools = tools || [];
            },
            error: () => {
              this.customTools = [];
            }
          });

          this.loadAgents();
        }
      }
    });

    this.chatHistory.push({
      role: 'system',
      content: 'Workspace initialized. Select an agent to start chatting.'
    });

    this.streamSub = this.stream.messages$.subscribe({
      next: (data) => this.handleStreamUpdate(data),
      error: () => this.handleStreamError()
    });

    this.routerSub = this.router.events
      .pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd))
      .subscribe((e) => {
        if (this.orgId && e.urlAfterRedirects.startsWith('/workspace')) {
          this.loadAgents();
          this.refreshTools();
        }
      });
  }

  loadSavedChats(): void {
    if (!this.orgId) return;
    this.api.getSessions().subscribe({
      next: (list) => (this.sessions = list || []),
      error: () => (this.sessions = [])
    });
    this.api.getSavedChats(this.orgId).subscribe({
      next: (list) => {
        this.savedChats = list || [];
      },
      error: () => {
        this.savedChats = [];
      }
    });
  }

  openSession(session: ChatSessionSummary): void {
    this.sessionId = session.id;
    this.api.getSession(session.id).subscribe({
      next: (res) => {
        if (res.agent_id) this.selectedAgentId = res.agent_id;
        this.chatHistory = (res.messages || []).map((m) => ({
          role: m.role === 'user' ? 'user' : (m.role === 'agent' ? 'agent' : 'system'),
          content: m.content,
          citations: m.citations || [],
          runId: m.run_id || undefined
        }));
        this.scrollToBottom();
      }
    });
  }

  removeSession(session: ChatSessionSummary): void {
    this.api.deleteSession(session.id).subscribe({
      next: () => {
        this.sessions = this.sessions.filter((s) => s.id !== session.id);
        if (this.sessionId === session.id) this.newSession();
      }
    });
  }

  ngOnDestroy() {
    if (this.streamSub) this.streamSub.unsubscribe();
    if (this.orgIdSub) this.orgIdSub.unsubscribe();
    if (this.routerSub) this.routerSub.unsubscribe();
    this.stream.disconnect();
    this.endDrag();
  }

  @HostListener('document:mousemove', ['$event'])
  onDocumentMouseMove(event: MouseEvent): void {
    if (!this.isDragging || !this.activeDragSide) return;
    event.preventDefault();

    if (this.activeDragSide === 'left') {
      const delta = event.clientX - this.dragStartX;
      this.leftWidth = this.clamp(this.dragStartWidth + delta, LEFT_MIN, LEFT_MAX);
    } else {
      const delta = this.dragStartX - event.clientX;
      this.rightWidth = this.clamp(this.dragStartWidth + delta, RIGHT_MIN, RIGHT_MAX);
    }
  }

  @HostListener('window:resize')
  onWindowResize(): void {
    this.applyResponsivePanels();
  }

  @HostListener('document:keydown.escape')
  onEscapeKey(): void {
    if (this.pendingApproval) {
      return;
    }
    if (this.showSpecDrawer) {
      this.showSpecDrawer = false;
      return;
    }
    if (window.innerWidth < 860 && (!this.leftCollapsed || !this.rightCollapsed)) {
      this.closeOverlayDrawers();
    }
  }

  closeOverlayDrawers(): void {
    if (window.innerWidth >= 860) return;
    this.leftCollapsed = true;
    this.rightCollapsed = true;
    this.saveLayout();
  }

  private applyResponsivePanels(): void {
    const w = window.innerWidth;
    if (w < 860) {
      this.leftCollapsed = true;
      this.rightCollapsed = true;
    } else if (w < 1120) {
      this.leftCollapsed = true;
      this.rightCollapsed = false;
      this.rightWidth = Math.min(this.rightWidth, 236);
    }
  }

  @HostListener('document:mouseup')
  onDocumentMouseUp(): void {
    if (this.isDragging) {
      this.endDrag();
      this.saveLayout();
    }
  }

  toggleLeftPanel(): void {
    if (this.leftCollapsed) {
      this.leftCollapsed = false;
      this.leftWidth = this.leftWidthBeforeCollapse;
    } else {
      this.leftWidthBeforeCollapse = this.leftWidth;
      this.leftCollapsed = true;
    }
    this.saveLayout();
  }

  toggleRightPanel(): void {
    if (this.rightCollapsed) {
      this.rightCollapsed = false;
      this.rightWidth = this.rightWidthBeforeCollapse;
    } else {
      this.rightWidthBeforeCollapse = this.rightWidth;
      this.rightCollapsed = true;
    }
    this.saveLayout();
  }

  startLeftResize(event: MouseEvent): void {
    event.preventDefault();
    this.isDragging = true;
    this.activeDragSide = 'left';
    this.dragStartX = event.clientX;
    this.dragStartWidth = this.leftWidth;
    document.body.classList.add('workspace-resizing');
  }

  startRightResize(event: MouseEvent): void {
    event.preventDefault();
    this.isDragging = true;
    this.activeDragSide = 'right';
    this.dragStartX = event.clientX;
    this.dragStartWidth = this.rightWidth;
    document.body.classList.add('workspace-resizing');
  }

  private endDrag(): void {
    this.isDragging = false;
    this.activeDragSide = null;
    document.body.classList.remove('workspace-resizing');
  }

  private clamp(value: number, min: number, max: number): number {
    return Math.min(max, Math.max(min, value));
  }

  private loadLayout(): void {
    try {
      const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
      if (!raw) return;
      const layout = JSON.parse(raw) as WorkspaceLayout;
      if (layout.leftWidth) this.leftWidth = this.clamp(layout.leftWidth, LEFT_MIN, LEFT_MAX);
      if (layout.rightWidth) this.rightWidth = this.clamp(layout.rightWidth, RIGHT_MIN, RIGHT_MAX);
      this.leftCollapsed = !!layout.leftCollapsed;
      this.rightCollapsed = !!layout.rightCollapsed;
      this.leftWidthBeforeCollapse = this.leftWidth;
      this.rightWidthBeforeCollapse = this.rightWidth;
    } catch {
      /* ignore corrupt storage */
    }
  }

  saveLayout(): void {
    const layout: WorkspaceLayout = {
      leftWidth: this.leftWidth,
      rightWidth: this.rightWidth,
      leftCollapsed: this.leftCollapsed,
      rightCollapsed: this.rightCollapsed
    };
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(layout));
  }

  loadAgents(): void {
    this.api.getAgents().subscribe({
      next: (agents) => {
        this.agents = agents || [];
        if (!this.selectedAgentId && this.agents.length > 0) {
          this.selectAgent(this.agents[0].id);
        }
        setTimeout(() => {
          animate('.wb-card', {
            y: [16, 0],
            opacity: [0.01, 1],
            duration: 420,
            delay: stagger(55),
            ease: 'out(4)'
          });
        }, 20);
      },
      error: () => {
        this.agents = [];
      }
    });
  }

  selectAgent(agentId: string): void {
    if (this.selectedAgentId === agentId) return;
    this.selectedAgentId = agentId;
    this.agentSwitchPulse = false;
    setTimeout(() => {
      this.agentSwitchPulse = true;
      animate('.wb-title, .wb-lead, .wb-trace, .wb-notice.is-spec', {
        y: [12, 0],
        opacity: [0.25, 1],
        duration: 380,
        delay: stagger(45),
        ease: 'out(4)'
      });
    }, 10);
    this.resetTrace();
    this.lastExecutionStatus = 'idle';

    const storageKey = `session_${this.orgId || 'global'}_${agentId}`;
    const stored = localStorage.getItem(storageKey);
    if (stored) {
      this.sessionId = stored;
    } else {
      this.sessionId = uuidv4();
      localStorage.setItem(storageKey, this.sessionId);
    }

    const agent = this.agents.find((a) => a.id === agentId);
    if (agent) {
      this.chatHistory.push({
        role: 'system',
        content: `Switched to agent: ${agent.name} (${agent.model_name})`
      });
    }
  }

  onAgentSelectChange(): void {
    if (this.selectedAgentId) {
      this.selectAgent(this.selectedAgentId);
    }
  }

  async submitPrompt() {
    if (!this.canChat || !this.prompt.trim()) {
      if (!this.orgId) {
        this.chatHistory.push({
          role: 'system',
          content: 'Assign an organization in Settings before chatting.'
        });
      } else if (!this.selectedAgentId) {
        this.chatHistory.push({
          role: 'system',
          content: 'Please select or create an agent before chatting.'
        });
      }
      return;
    }

    const userText = this.prompt;
    this.chatHistory.push({ role: 'user', content: userText });
    this.prompt = '';
    this.isExecuting = true;
    this.hasStreamedToken = false;
    this.lastExecutionStatus = 'running';
    this.setTraceStep('route', 'active');

    this.chatHistory.push({ role: 'agent', content: 'Thinking…', isStreaming: true });
    this.scrollToBottom();

    try {
      this.api.runAgent(this.orgId || undefined, this.selectedAgentId, this.sessionId, userText).subscribe({
        next: (res) => {
          this.activeTaskId = res.task_id;
          this.loadSavedChats();
          this.stream.connect(res.task_id, res.ws_ticket);
        },
        error: (err) => {
          console.error(err);
          this.updateLatestAgentMessage(
            'Error: Could not connect to API. ' + (err.error?.detail || err.message || '')
          );
          this.isExecuting = false;
          this.activeTaskId = null;
        }
      });
    } catch (e) {
      console.error(e);
      this.updateLatestAgentMessage('Error: ' + String(e));
      this.isExecuting = false;
    }
  }

  saveCurrentChat(): void {
    if (!this.orgId) {
      this.chatHistory.push({ role: 'system', content: 'Cannot save chat: no organization selected.' });
      return;
    }
    const title = prompt('Title for saved chat', `Chat ${new Date().toLocaleString()}`) || `Chat ${new Date().toLocaleString()}`;
    const payload = JSON.stringify(this.chatHistory);
    this.api.saveChat(this.orgId, title, payload, this.selectedAgentId || undefined, this.sessionId).subscribe({
      next: (res) => {
        this.chatHistory.push({ role: 'system', content: 'Chat saved.' });
        this.loadSavedChats();
      },
      error: (err) => {
        console.error(err);
        this.chatHistory.push({ role: 'system', content: 'Failed to save chat.' });
      }
    });
  }

  loadSavedChat(chat: any): void {
    try {
      const parsed = JSON.parse(chat.content);
      if (Array.isArray(parsed)) {
        this.chatHistory = parsed;
      } else {
        this.chatHistory = [{ role: 'system', content: String(chat.content) }];
      }
      if (chat.agent_id) {
        this.selectedAgentId = chat.agent_id;
      }
      if (chat.session_id) {
        this.sessionId = chat.session_id;
      }
    } catch {
      this.chatHistory.push({ role: 'system', content: 'Could not parse saved chat content.' });
    }
  }

  editSavedChat(chat: any): void {
    const newTitle = prompt('Edit title', chat.title);
    if (newTitle === null) return;
    const newContent = prompt('Edit content (JSON)', chat.content);
    if (newContent === null) return;
    this.api.updateChat(chat.id, newTitle, newContent).subscribe({
      next: () => this.loadSavedChats(),
      error: () => this.chatHistory.push({ role: 'system', content: 'Failed to update saved chat.' })
    });
  }

  deleteSavedChat(chat: any): void {
    if (!confirm('Delete saved chat?')) return;
    this.api.deleteChat(chat.id).subscribe({
      next: () => this.loadSavedChats(),
      error: () => this.chatHistory.push({ role: 'system', content: 'Failed to delete saved chat.' })
    });
  }

  renderMessage(content: string, _isStreaming?: boolean): string {
    if (!content) return '';
    // Escape HTML once before inserting markup
    const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    let out = esc(content);
    // code blocks (already HTML-escaped above)
    out = out.replace(/```([\s\S]*?)```/g, (_m, p1) => '<pre><code>' + p1 + '</code></pre>');
    // headings
    out = out.replace(/^###### (.*)$/gm, '<h6>$1</h6>');
    out = out.replace(/^##### (.*)$/gm, '<h5>$1</h5>');
    out = out.replace(/^#### (.*)$/gm, '<h4>$1</h4>');
    out = out.replace(/^### (.*)$/gm, '<h3>$1</h3>');
    out = out.replace(/^## (.*)$/gm, '<h2>$1</h2>');
    out = out.replace(/^# (.*)$/gm, '<h1>$1</h1>');
    // unordered lists
    out = out.replace(/(^|\n)- (.*?)(?=\n|$)/g, (_m, _p1, p2) => '\n<li>' + p2 + '</li>');
    // wrap consecutive <li> into <ul>
    out = out.replace(/(?:<li>[\s\S]*?<\/li>\s*)+/g, (m) => '<ul>' + m + '</ul>');
    // bold **text**
    out = out.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    // inline code
    out = out.replace(/`([^`]+)`/g, '<code>$1</code>');

    return this.sanitizer.sanitize(SecurityContext.HTML, out) || '';
  }

  onFileSelected(event: any) {
    const file: File = event.target.files && event.target.files[0];
    if (!file) return;
    if (!this.orgId) {
      this.chatHistory.push({
        role: 'system',
        content: 'Please select or create an organization before uploading documents.'
      });
      return;
    }

    this.chatHistory.push({ role: 'system', content: `Uploading ${file.name}...` });
    this.api.uploadDocument(this.orgId, file).subscribe({
      next: () => {
        this.chatHistory.push({ role: 'system', content: `Uploaded and ingested ${file.name}.` });
        this.api.getDocuments(this.orgId || undefined).subscribe({
          next: (docs: any[]) => {
            this.documents = docs || [];
          }
        });
      },
      error: (err) => {
        console.error(err);
        this.chatHistory.push({
          role: 'system',
          content: `Upload failed: ${err.error?.detail || err.message || 'Unknown error'}`
        });
      }
    });
  }

  deleteDocument(filename: string) {
    if (!this.orgId) return;
    if (!confirm(`Delete all document chunks for "${filename}"? This cannot be undone.`)) return;
    this.api.deleteDocument(this.orgId, filename).subscribe({
      next: () => {
        this.documents = this.documents.filter((d) => d.filename !== filename);
        this.chatHistory.push({ role: 'system', content: `Deleted ${filename}` });
      },
      error: () => {
        this.chatHistory.push({ role: 'system', content: `Failed to delete ${filename}` });
      }
    });
  }

  refreshTools(): void {
    if (!this.orgId) return;
    this.api.getCustomTools(this.orgId).subscribe({
      next: (tools) => (this.customTools = tools || [])
    });
  }

  goToCreateTools(): void {
    this.router.navigate(['/tools/create']);
  }

  goToCreateAgent(): void {
    this.router.navigate(['/agents/create']);
  }

  private handleStreamUpdate(data: any) {
    if (data.status === 'started') {
      this.lastExecutionStatus = 'running';
      if (data.run_id) this.currentRunId = data.run_id;
      this.setTraceStep('llm', 'active');
      if (!this.hasStreamedToken) this.updateLatestAgentMessage('Agent initialized. Thinking…');
    } else if (data.status === 'token' && typeof data.delta === 'string') {
      this.lastExecutionStatus = 'running';
      this.setTraceStep('llm', 'active');
      const lastMsg = this.chatHistory[this.chatHistory.length - 1];
      if (lastMsg && lastMsg.role === 'agent') {
        if (!this.hasStreamedToken) {
          lastMsg.content = '';
          this.hasStreamedToken = true;
        }
        lastMsg.content += data.delta;
        lastMsg.isStreaming = true;
        this.scrollToBottom();
      }
      return;
    } else if (data.status === 'processing') {
      this.lastExecutionStatus = 'running';
      if (data.step === 'span' && data.span) {
        const st = data.span.span_type;
        if (st === 'route') this.setTraceStep('route', 'active');
        else if (st === 'rag_retrieve') this.setTraceStep('rag', 'active');
        else if (st === 'llm_call') this.setTraceStep('llm', 'active');
        else if (st === 'tool_call') this.setTraceStep('tool', 'active');
        return;
      }
      if (data.step === 'route') {
        this.setTraceStep('route', 'active');
      } else if (data.step === 'citations' && Array.isArray(data.citations)) {
        this.setTraceStep('rag', 'active');
        const lastMsg = this.chatHistory[this.chatHistory.length - 1];
        if (lastMsg && lastMsg.role === 'agent') {
          lastMsg.citations = data.citations;
        }
      } else if (data.step === 'tools') {
        this.setTraceStep('tool', 'active');
      } else if (data.step === 'agent') {
        this.setTraceStep('llm', 'active');
      }
      this.updateLatestAgentMessage(`[Thinking] ${data.message}`);
    } else if (data.status === 'approval_required') {
      this.lastExecutionStatus = 'approval';
      this.setTraceStep('tool', 'active');
      this.pendingApproval = {
        approval_id: data.approval_id,
        task_id: data.task_id,
        tool_name: data.tool_name,
        tool_id: data.tool_id,
        risk_tier: data.risk_tier,
        args_preview: data.args_preview,
        message: data.message
      };
      this.updateLatestAgentMessage(
        `Waiting for your approval to run "${data.tool_name}" (${data.risk_tier} risk)...`,
        true
      );
    } else if (data.status === 'completed') {
      this.pendingApproval = null;
      this.lastExecutionStatus = 'done';
      this.setTraceStep('done', 'complete');
      const lastMsg = this.chatHistory[this.chatHistory.length - 1];
      if (lastMsg && lastMsg.role === 'agent') {
        if (data.run_id) lastMsg.runId = data.run_id;
        else if (this.currentRunId) lastMsg.runId = this.currentRunId;
        if (Array.isArray(data.citations) && data.citations.length) lastMsg.citations = data.citations;
      }
      this.updateLatestAgentMessage(data.result, false);
      this.isExecuting = false;
      this.activeTaskId = null;
      this.hasStreamedToken = false;
      this.stream.disconnect();
      this.loadSavedChats();
    } else if (data.status === 'cancelled') {
      this.pendingApproval = null;
      this.lastExecutionStatus = 'idle';
      this.resetTrace();
      const lastMsg = this.chatHistory[this.chatHistory.length - 1];
      if (lastMsg && lastMsg.role === 'agent') {
        lastMsg.content = data.result || (lastMsg.content ? `${lastMsg.content}\n\n[Stopped by user]` : '[Stopped by user]');
        lastMsg.isStreaming = false;
        if (data.run_id) lastMsg.runId = data.run_id;
      }
      this.isExecuting = false;
      this.activeTaskId = null;
      this.hasStreamedToken = false;
      this.stream.disconnect();
      this.loadSavedChats();
    } else if (data.status === 'failed' || data.status === 'error') {
      this.pendingApproval = null;
      this.lastExecutionStatus = 'error';
      this.setTraceStep('done', 'error');
      this.updateLatestAgentMessage(
        `Error: ${data.error || data.message || 'Agent execution failed.'}`,
        false
      );
      this.isExecuting = false;
      this.activeTaskId = null;
      this.hasStreamedToken = false;
      this.stream.disconnect();
      this.loadSavedChats();
    } else if (data.status === 'closed' && this.isExecuting) {
      this.pendingApproval = null;
      this.lastExecutionStatus = 'error';
      this.setTraceStep('done', 'error');
      this.updateLatestAgentMessage('Error: WebSocket connection closed before completion.', false);
      this.isExecuting = false;
      this.activeTaskId = null;
      this.hasStreamedToken = false;
    }
  }

  cancelRun(): void {
    if (!this.activeTaskId) return;
    const tid = this.activeTaskId;
    this.api.cancelAgentTask(tid).subscribe({
      next: () => {
        this.chatHistory.push({ role: 'system', content: 'Cancellation requested.' });
      },
      error: () => {
        this.chatHistory.push({ role: 'system', content: 'Could not cancel task.' });
      }
    });
  }

  respondToApproval(approved: boolean): void {
    if (!this.pendingApproval || this.isSubmittingApproval) return;

    this.isSubmittingApproval = true;
    const approvalId = this.pendingApproval.approval_id;
    const toolName = this.pendingApproval.tool_name;

    this.api.respondToolApproval(approvalId, approved).subscribe({
      next: () => {
        this.isSubmittingApproval = false;
        this.pendingApproval = null;
        this.updateLatestAgentMessage(
          approved
            ? `Approved "${toolName}". Resuming agent...`
            : `Denied "${toolName}". Agent will continue without this tool.`,
          true
        );
      },
      error: () => {
        this.isSubmittingApproval = false;
        this.updateLatestAgentMessage('Failed to submit approval. Try again.', true);
      }
    });
  }

  private handleStreamError() {
    this.pendingApproval = null;
    this.updateLatestAgentMessage('Error: WebSocket connection lost.', false);
    this.isExecuting = false;
  }

  private updateLatestAgentMessage(text: string, isStreaming: boolean = true) {
    const lastMsg = this.chatHistory[this.chatHistory.length - 1];
    if (lastMsg && lastMsg.role === 'agent') {
      lastMsg.content = text;
      lastMsg.isStreaming = isStreaming;
    }
    this.scrollToBottom();
  }
}
