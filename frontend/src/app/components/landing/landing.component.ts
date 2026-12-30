import { Component, ElementRef, HostListener, OnDestroy, OnInit, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { BrandMarkComponent } from '../brand-mark/brand-mark.component';
import { BRAND_COPYRIGHT, BRAND_NAME } from '../../core/brand';

interface SubsystemCard {
  index: string;
  tag: string;
  title: string;
  desc: string;
  accent: string;
  code: string;
}

interface RuntimeSegment {
  id: string;
  label: string;
  color: string;
  share: number;
  role: string;
  detail: string;
  metric: string;
}

@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [CommonModule, RouterLink, BrandMarkComponent],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.scss'
})
export class LandingComponent implements OnInit, OnDestroy {
  @ViewChild('landingScroll') landingScroll?: ElementRef<HTMLElement>;

  readonly brandName = BRAND_NAME;
  readonly brandCopyright = BRAND_COPYRIGHT;
  readonly installCmd = 'docker compose --profile embedroute up -d';
  copiedCmd = false;

  scrollProgress = 0;
  activeStageIndex = 0;
  dialRotateX = 0;
  dialRotateY = 0;
  selectedSegmentId = 'embedroute';

  readonly traceStages = ['INGEST', 'MEMORY', 'ROUTE', 'EXECUTE', 'AUDIT'];
  readonly rulerTicks = Array.from({ length: 40 }, (_, i) => i);

  readonly subsystems: SubsystemCard[] = [
    {
      index: '01',
      tag: 'HYBRID RAG',
      title: 'Dense + lexical recall with citations.',
      desc: 'Fuses pgvector HNSW embeddings with Postgres GIN BM25 via Reciprocal Rank Fusion and optional EmbedRoute reranking.',
      accent: '#26F2D5',
      code: `fused = reciprocal_rank_fusion(
  dense_rows,   # pgvector HNSW
  lexical_rows, # ts_rank_cd BM25
  k=60
)
ranked = rerank_documents(q, docs, top_n=3)`
    },
    {
      index: '02',
      tag: 'TOOL SANDBOX',
      title: 'Static AST checks & isolated runners.',
      desc: 'Blocks dunder traversal, forbidden imports, and __builtins__ access while isolating stdout and routing GPU tools to dedicated queues.',
      accent: '#B7FF54',
      code: `report = validate_tool_for_save(
  code=tool.python_code,
  test_input=tool.test_input
)
# runtime: "cpu_sandbox" | "gpu_worker"`
    },
    {
      index: '03',
      tag: 'MCP MESH',
      title: 'Streamable HTTP & SSE tool discovery.',
      desc: 'Connect external Model Context Protocol servers with encrypted auth headers, SSRF guards, and per-agent bindings.',
      accent: '#7C85FF',
      code: `client = HttpMcpClient(
  endpoint_url=server.url,
  auth_header=decrypt(server.auth)
)
info, tools = client.discover_tools()`
    },
    {
      index: '04',
      tag: 'MULTI-PROVIDER',
      title: 'NVIDIA NIM, Gemini, or local GPU.',
      desc: 'Swap providers per agent behind one LangGraph-compatible adapter. Prototype free on NVIDIA NIM or run offline via EmbedRoute.',
      accent: '#FFD66A',
      code: `llm = build_chat_model(
  provider="nvidia",  # or "embedroute"
  model_name="meta/llama-3.1-8b-instruct",
  api_key=org_secret
)`
    },
    {
      index: '05',
      tag: 'EMBEDROUTE GPU',
      title: 'Zero-CUDA acceleration on any GPU.',
      desc: 'Single Rust + wgpu binary for Vulkan, Metal, and DX12 embeddings, reranking, and semantic routing with X-Tenant-Id isolation.',
      accent: '#8DFF55',
      code: `POST /v1/embeddings
X-Tenant-Id: org_42
{ "model": "bge-small-en-v1.5",
  "dimensions": 384 }`
    },
    {
      index: '06',
      tag: 'HITL & AUDIT',
      title: 'Durable approvals & immutable logs.',
      desc: 'Single-use WebSocket tickets, org-scoped approval queues persisted to Postgres, RBAC roles, and per-run usage metering.',
      accent: '#FF4B4B',
      code: `submit_approval_decision(
  approval_id=req.id,
  approved=True,
  org_id=current_user.org_id
)`
    }
  ];

  readonly runtimeSegments: RuntimeSegment[] = [
    {
      id: 'embedroute',
      label: 'EmbedRoute',
      color: '#8DFF55',
      share: 22,
      role: 'Zero-CUDA GPU Engine',
      detail: 'Rust + wgpu sidecar handling 384d embeddings, reranking, and sub-millisecond L1/L1.5 routing across Vulkan, DX12, and Metal.',
      metric: '384d / zero CUDA'
    },
    {
      id: 'postgres',
      label: 'pgvector + FTS',
      color: '#26F2D5',
      share: 22,
      role: 'Hybrid Vector Store',
      detail: 'PostgreSQL 16 combining HNSW cosine indexes, GIN full-text BM25, LangGraph checkpoints, audit logs, and durable approvals.',
      metric: 'HNSW + BM25 RRF'
    },
    {
      id: 'workers',
      label: 'Celery GPU/CPU',
      color: '#B7FF54',
      share: 16,
      role: 'Queue Orchestration',
      detail: 'Separate `celery` and `gpu` queues protect local VRAM (concurrency=1) while streaming task steps over Redis Pub/Sub.',
      metric: 'celery + gpu queues'
    },
    {
      id: 'mcp',
      label: 'MCP Mesh',
      color: '#7C85FF',
      share: 14,
      role: 'External Tool Protocol',
      detail: 'Standards-compliant JSON-RPC 2.0 Streamable HTTP client with SSE parsing, SSRF metadata blocking, and encrypted headers.',
      metric: 'JSON-RPC 2.0 / SSE'
    },
    {
      id: 'providers',
      label: 'NIM / Gemini',
      color: '#FFD66A',
      share: 14,
      role: 'Model Router',
      detail: 'Per-agent switching across NVIDIA NIM free prototyping endpoints, Gemini BYOK, Ollama, and local OpenAI-compatible servers.',
      metric: '5 providers'
    },
    {
      id: 'guardrails',
      label: 'Auth & HITL',
      color: '#FF4B4B',
      share: 12,
      role: 'Security Boundary',
      detail: 'Single-use Redis WebSocket tickets, rotatable org invite codes, Fernet BYOK vault, RBAC roles, and org-scoped tool approvals.',
      metric: 'zero cross-tenant leak'
    }
  ];

  private copyTimer: ReturnType<typeof setTimeout> | null = null;
  private scrollEl: HTMLElement | null = null;

  constructor(private router: Router) {}

  get selectedSegment(): RuntimeSegment {
    return this.runtimeSegments.find((s) => s.id === this.selectedSegmentId) || this.runtimeSegments[0];
  }

  get coreTransform(): string {
    const rot = this.scrollProgress * 220;
    return `perspective(900px) rotateX(${this.dialRotateX}deg) rotateY(${this.dialRotateY}deg) rotateZ(${rot * 0.25}deg)`;
  }

  ngOnInit(): void {
    // Listen to scrolling on the parent <main> container used by app shell
    setTimeout(() => {
      const mainEl = document.querySelector('main');
      if (mainEl) {
        this.scrollEl = mainEl as HTMLElement;
        this.scrollEl.addEventListener('scroll', this.onHostScroll, { passive: true });
      }
    });
  }

  ngOnDestroy(): void {
    if (this.copyTimer) clearTimeout(this.copyTimer);
    if (this.scrollEl) {
      this.scrollEl.removeEventListener('scroll', this.onHostScroll);
    }
  }

  private onHostScroll = (): void => {
    if (!this.scrollEl) return;
    const max = Math.max(1, this.scrollEl.scrollHeight - this.scrollEl.clientHeight);
    this.scrollProgress = Math.min(1, Math.max(0, this.scrollEl.scrollTop / max));
    this.activeStageIndex = Math.min(
      this.traceStages.length - 1,
      Math.floor(this.scrollProgress * this.traceStages.length)
    );
  };

  @HostListener('mousemove', ['$event'])
  onMouseMove(event: MouseEvent): void {
    const nx = event.clientX / Math.max(1, window.innerWidth) - 0.5;
    const ny = event.clientY / Math.max(1, window.innerHeight) - 0.5;
    this.dialRotateY = Number((nx * 14).toFixed(2));
    this.dialRotateX = Number((-ny * 12).toFixed(2));
  }

  copyInstallCmd(): void {
    navigator.clipboard?.writeText(this.installCmd).catch(() => {});
    this.copiedCmd = true;
    if (this.copyTimer) clearTimeout(this.copyTimer);
    this.copyTimer = setTimeout(() => (this.copiedCmd = false), 1800);
  }

  selectSegment(id: string): void {
    this.selectedSegmentId = id;
  }

  jumpToStage(index: number): void {
    if (!this.scrollEl) return;
    const ratio = index / Math.max(1, this.traceStages.length - 1);
    const max = Math.max(0, this.scrollEl.scrollHeight - this.scrollEl.clientHeight);
    this.scrollEl.scrollTo({ top: max * ratio, behavior: 'smooth' });
  }

  goToLogin(): void {
    this.router.navigate(['/login']);
  }
}
