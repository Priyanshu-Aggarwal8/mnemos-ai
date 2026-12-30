import {
  AfterViewInit,
  Component,
  ElementRef,
  HostListener,
  OnDestroy,
  OnInit,
  ViewChild
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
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
  imports: [CommonModule, RouterLink],
  templateUrl: './landing.component.html',
  styleUrl: './landing.component.scss'
})
export class LandingComponent implements OnInit, AfterViewInit, OnDestroy {
  @ViewChild('dialCanvas') dialCanvas?: ElementRef<HTMLCanvasElement>;

  readonly brandName = BRAND_NAME;
  readonly brandCopyright = BRAND_COPYRIGHT;
  readonly installCmd = 'docker compose up -d';
  copiedCmd = false;

  scrollProgress = 0;
  activeStageIndex = 0;
  showScrubber = false;
  selectedSegmentId = 'embedroute';

  readonly traceStages = ['INGEST', 'MEMORY', 'ROUTE', 'EXECUTE', 'AUDIT'];
  readonly rulerTicks = Array.from({ length: 48 }, (_, i) => i);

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
)`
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
)`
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
  provider="nvidia",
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
      detail: 'Separate celery and gpu queues protect local VRAM (concurrency=1) while streaming task steps over Redis Pub/Sub.',
      metric: 'celery + gpu queues'
    },
    {
      id: 'mcp',
      label: 'MCP Mesh',
      color: '#7C85FF',
      share: 14,
      role: 'External Tool Protocol',
      detail: 'JSON-RPC 2.0 Streamable HTTP client with SSE parsing, SSRF metadata blocking, and encrypted headers.',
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
  private rafId: number | null = null;
  private pointerX = 0;
  private pointerY = 0;
  private smoothX = 0;
  private smoothY = 0;

  constructor(private router: Router) {}

  get selectedSegment(): RuntimeSegment {
    return this.runtimeSegments.find((s) => s.id === this.selectedSegmentId) || this.runtimeSegments[0];
  }

  ngOnInit(): void {
    setTimeout(() => {
      const mainEl = document.querySelector('main');
      if (mainEl) {
        this.scrollEl = mainEl as HTMLElement;
        this.scrollEl.addEventListener('scroll', this.onHostScroll, { passive: true });
      }
    });
  }

  ngAfterViewInit(): void {
    this.startDialAnimation();
  }

  ngOnDestroy(): void {
    if (this.copyTimer) clearTimeout(this.copyTimer);
    if (this.rafId !== null) cancelAnimationFrame(this.rafId);
    if (this.scrollEl) {
      this.scrollEl.removeEventListener('scroll', this.onHostScroll);
    }
  }

  private onHostScroll = (): void => {
    if (!this.scrollEl) return;
    const max = Math.max(1, this.scrollEl.scrollHeight - this.scrollEl.clientHeight);
    this.scrollProgress = Math.min(1, Math.max(0, this.scrollEl.scrollTop / max));
    this.showScrubber = this.scrollEl.scrollTop > 180;
    this.activeStageIndex = Math.min(
      this.traceStages.length - 1,
      Math.floor(this.scrollProgress * this.traceStages.length)
    );
  };

  @HostListener('mousemove', ['$event'])
  onMouseMove(event: MouseEvent): void {
    this.pointerX = (event.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
    this.pointerY = (event.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
  }

  private startDialAnimation(): void {
    const canvas = this.dialCanvas?.nativeElement;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const size = 540;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.scale(dpr, dpr);

    const cx = size / 2;
    const cy = size / 2;
    const ringColors = ['#00FFAA', '#FFE22A', '#4D9CFF', '#8DFF55', '#26F2D5', '#FF7D36'];

    const draw = (now: number) => {
      const t = now * 0.001;
      this.smoothX += (this.pointerX - this.smoothX) * 0.06;
      this.smoothY += (this.pointerY - this.smoothY) * 0.06;

      ctx.clearRect(0, 0, size, size);

      // Subtle cylindrical metallic housing behind the lens (3D tilt illusion)
      const tiltX = this.smoothX * 16;
      const tiltY = this.smoothY * 14 - 46;
      for (let i = 10; i >= 1; i--) {
        const f = i / 10;
        const bx = cx + tiltX * f;
        const by = cy + tiltY * f;
        const br = 204 - i * 3.5;
        ctx.beginPath();
        ctx.arc(bx, by, br, 0, Math.PI * 2);
        const shade = 22 + (10 - i) * 3;
        ctx.fillStyle = `rgb(${shade}, ${shade - 1}, ${shade - 2})`;
        ctx.fill();
        ctx.strokeStyle = i % 2 === 0 ? 'rgba(255,140,80,0.16)' : 'rgba(246,244,242,0.06)';
        ctx.lineWidth = 1.25;
        ctx.stroke();
      }

      // Main obsidian bezel ring
      const outerR = 206;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR, 0, Math.PI * 2);
      ctx.fillStyle = '#0d0d0c';
      ctx.fill();
      ctx.strokeStyle = '#3a3836';
      ctx.lineWidth = 2;
      ctx.stroke();

      // 6 glowing segmented spectrum arcs around the bezel
      const segCount = ringColors.length;
      const gap = 0.055;
      const segSpan = (Math.PI * 2) / segCount;
      const rotOffset = -Math.PI / 2 + Math.sin(t * 0.35) * 0.12 + this.scrollProgress * 2.2;
      for (let s = 0; s < segCount; s++) {
        const start = rotOffset + s * segSpan + gap;
        const end = rotOffset + (s + 1) * segSpan - gap;
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, outerR - 8, start, end);
        ctx.strokeStyle = ringColors[s];
        ctx.lineWidth = 3.5;
        ctx.lineCap = 'round';
        ctx.shadowColor = ringColors[s];
        ctx.shadowBlur = 12;
        ctx.stroke();
        ctx.restore();
      }

      // Inner recessed track + 120 radial crimson/graphite tick marks
      const tickOuter = outerR - 22;
      const tickInner = outerR - 30;
      for (let i = 0; i < 120; i++) {
        const angle = (i / 120) * Math.PI * 2;
        const isMajor = i % 10 === 0;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(angle) * tickOuter, cy + Math.sin(angle) * tickOuter);
        ctx.lineTo(
          cx + Math.cos(angle) * (isMajor ? tickInner - 5 : tickInner),
          cy + Math.sin(angle) * (isMajor ? tickInner - 5 : tickInner)
        );
        ctx.strokeStyle = isMajor ? 'rgba(255, 75, 75, 0.72)' : 'rgba(255, 75, 75, 0.25)';
        ctx.lineWidth = isMajor ? 1.5 : 1;
        ctx.stroke();
      }

      // Inner CRT glass aperture
      const glassR = outerR - 42;
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, glassR, 0, Math.PI * 2);
      ctx.clip();

      const glassGrad = ctx.createRadialGradient(
        cx - glassR * 0.2,
        cy - glassR * 0.25,
        12,
        cx,
        cy,
        glassR
      );
      glassGrad.addColorStop(0, '#261414');
      glassGrad.addColorStop(0.65, '#120f0f');
      glassGrad.addColorStop(1, '#080807');
      ctx.fillStyle = glassGrad;
      ctx.fillRect(cx - glassR, cy - glassR, glassR * 2, glassR * 2);

      // Horizontal CRT scanlines inside the glass
      ctx.strokeStyle = 'rgba(255, 75, 75, 0.24)';
      ctx.lineWidth = 1;
      for (let y = cy - glassR + 4; y < cy + glassR; y += 4.5) {
        const dy = Math.abs(y - cy) / glassR;
        if (dy > 0.72) continue;
        ctx.beginPath();
        ctx.moveTo(cx - glassR * 0.85, y);
        ctx.lineTo(cx + glassR * 0.85, y);
        ctx.stroke();
      }

      // Animated spring-response crimson dot wave
      const dots = 28;
      const waveLeft = cx - glassR * 0.66;
      const waveW = glassR * 1.32;
      const phase = (t * 0.65) % 1;
      for (let d = 0; d < dots; d++) {
        const u = d / (dots - 1);
        const x = waveLeft + u * waveW;
        // Spring ease-out envelope with slight overshoot ripple
        const baseY = 1 - Math.exp(-5.4 * u) * Math.cos(1.6 * u);
        const ripple = Math.sin(u * 12 - t * 3.8) * 0.045 * Math.sin(u * Math.PI);
        const y = cy + glassR * 0.42 - (baseY + ripple) * glassR * 0.68;
        const glowDist = Math.abs(u - phase);
        const pulse = Math.max(0, 1 - glowDist * 5);

        ctx.beginPath();
        ctx.arc(x, y, 2.7 + pulse * 1.6, 0, Math.PI * 2);
        ctx.fillStyle = pulse > 0.25 ? '#FF7D7D' : '#FF4B4B';
        ctx.shadowColor = '#FF4B4B';
        ctx.shadowBlur = 4 + pulse * 12;
        ctx.fill();
      }
      ctx.shadowBlur = 0;

      // Upper lens glass reflection glare arc
      ctx.beginPath();
      ctx.ellipse(cx - 24, cy - 110, 118, 60, -0.18, 0.2, Math.PI - 0.2);
      ctx.fillStyle = 'rgba(246, 244, 242, 0.065)';
      ctx.fill();

      ctx.restore();

      // Inner lens rim ring
      ctx.beginPath();
      ctx.arc(cx, cy, glassR, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(246, 244, 242, 0.14)';
      ctx.lineWidth = 1.5;
      ctx.stroke();

      this.rafId = requestAnimationFrame(draw);
    };

    this.rafId = requestAnimationFrame(draw);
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

  scrollToSubsystems(): void {
    document.getElementById('subsystems')?.scrollIntoView({ behavior: 'smooth' });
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
