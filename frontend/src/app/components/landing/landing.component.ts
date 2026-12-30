import {
  AfterViewInit,
  Component,
  ElementRef,
  HostListener,
  OnDestroy,
  ViewChild
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterLink } from '@angular/router';
import { animate, createScope, createTimeline, onScroll, stagger } from 'animejs';
import { BRAND_COPYRIGHT } from '../../core/brand';

interface ChapterMeta {
  id: string;
  num: string;
  label: string;
  accent: string;
  snippet: string;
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
export class LandingComponent implements AfterViewInit, OnDestroy {
  @ViewChild('rootEl') rootEl?: ElementRef<HTMLElement>;
  @ViewChild('scrollTrack') scrollTrack?: ElementRef<HTMLElement>;
  @ViewChild('dialCanvas') dialCanvas?: ElementRef<HTMLCanvasElement>;
  @ViewChild('cadSection') cadSection?: ElementRef<HTMLElement>;
  @ViewChild('modulesSection') modulesSection?: ElementRef<HTMLElement>;

  modProgress = 0;
  readonly modLayers = [
    { name: 'EmbedRoute (wgpu)', spec: 'Zero CUDA', pct: 28, color: '#5865F2' },
    { name: 'pgvector HNSW + BM25', spec: '384-dim', pct: 20, color: '#23A55A' },
    { name: 'AST Tool Sandbox', spec: 'Isolated IPC', pct: 16, color: '#F0B232' },
    { name: 'Redis Cancel & PubSub', spec: '<1ms flag', pct: 12, color: '#5865F2' },
    { name: 'SHA-256 Audit Chain', spec: 'Tamper-proof', pct: 14, color: '#23A55A' },
    { name: 'Ollama q4_k Pull', spec: 'Local LLM', pct: 10, color: '#949BA4' }
  ];

  readonly brandCopyright = BRAND_COPYRIGHT;
  readonly installCmd = 'docker compose up -d';
  copiedCmd = false;

  scrollProgress = 0;
  activeChapterIndex = 0;
  showScrubber = false;
  selectedSegmentId = 'embedroute';

  // Light-mode CAD toolbox scroll state
  cadProgress = 0;
  readonly cadNodes = ['Trigger Input', 'before_model Hook', 'Progressive Skills', 'Hybrid RAG (HNSW)', 'Qwen2.5 / Ollama', 'MCP Tool Call', 'Loop Guard', 'SHA-256 Audit'];
  readonly cadSpecs = [
    { k: 'mode', v: 'react' },
    { k: 'max_steps', v: '8' },
    { k: 'doom_loop', v: '2x block' },
    { k: 'cancel_flag', v: 'redis ttl' },
    { k: 'streaming', v: 'sse token' }
  ];
  readonly cadLeftCallouts = [
    { text: 'HARNESS', d: 'M 142 96 L 178 96 L 268 140', cx: 268, cy: 140, ty: 100 },
    { text: 'HOOKS', d: 'M 142 140 L 190 140 L 264 162', cx: 264, cy: 162, ty: 144 },
    { text: 'SKILLS', d: 'M 142 184 L 182 184 L 262 184', cx: 262, cy: 184, ty: 188 },
    { text: 'LOOP GUARD', d: 'M 142 228 L 196 228 L 268 206', cx: 268, cy: 206, ty: 232 },
    { text: 'WEBHOOKS', d: 'M 142 272 L 214 272 L 280 228', cx: 280, cy: 228, ty: 276 }
  ];
  readonly cadRightCallouts = [
    { text: 'HYBRID RAG', d: 'M 558 96 L 522 96 L 432 140', cx: 432, cy: 140, ty: 100 },
    { text: 'MCP 2.0', d: 'M 558 140 L 510 140 L 436 162', cx: 436, cy: 162, ty: 144 },
    { text: 'AST SANDBOX', d: 'M 558 184 L 518 184 L 438 184', cx: 438, cy: 184, ty: 188 },
    { text: 'SHA-256', d: 'M 558 228 L 504 228 L 432 206', cx: 432, cy: 206, ty: 232 },
    { text: 'EMBEDROUTE', d: 'M 558 272 L 486 272 L 420 228', cx: 420, cy: 228, ty: 276 }
  ];

  readonly chapters: ChapterMeta[] = [
    {
      id: 'hero',
      num: '01',
      label: 'CORE',
      accent: '#5865F2',
      snippet: `mnemos.boot({ runtime: "embedroute", cuda: false })`
    },
    {
      id: 'harness',
      num: '02',
      label: 'HARNESS',
      accent: '#5865F2',
      snippet: `verify_chain(spans)  # valid: true, sha256 chained`
    },
    {
      id: 'rag',
      num: '03',
      label: 'RAG',
      accent: '#7983F5',
      snippet: `fused = reciprocal_rank_fusion(hnsw, bm25, k=60)`
    },
    {
      id: 'mcp',
      num: '04',
      label: 'MCP',
      accent: '#949CF7',
      snippet: `POST /mcp/servers/{id}/call  # live JSON tool test`
    },
    {
      id: 'gpu',
      num: '05',
      label: 'GPU',
      accent: '#23A55A',
      snippet: `POST /governance/ollama/pull  # quantized local LLM`
    },
    {
      id: 'deploy',
      num: '06',
      label: 'DEPLOY',
      accent: '#5865F2',
      snippet: `docker compose --profile embedroute up -d`
    }
  ];

  readonly rulerTicks = Array.from({ length: 48 }, (_, i) => i);

  readonly runtimeSegments: RuntimeSegment[] = [
    {
      id: 'embedroute',
      label: 'EmbedRoute',
      color: '#5865F2',
      share: 26,
      role: 'Zero-CUDA GPU Engine',
      detail: 'Rust + wgpu binary running 384d embeddings, reranking, and sub-millisecond routing across Vulkan, DX12, and Metal.',
      metric: '384d / 0 CUDA'
    },
    {
      id: 'postgres',
      label: 'pgvector + FTS',
      color: '#4752C4',
      share: 22,
      role: 'Hybrid Vector Store',
      detail: 'PostgreSQL 16 combining HNSW cosine indexes, GIN full-text BM25, LangGraph checkpoints, audit logs, and approvals.',
      metric: 'HNSW + BM25'
    },
    {
      id: 'workers',
      label: 'Celery GPU',
      color: '#23A55A',
      share: 16,
      role: 'Queue Orchestration',
      detail: 'Dedicated celery and gpu queues protect local VRAM (concurrency=1) while streaming step events over Redis.',
      metric: 'celery + gpu'
    },
    {
      id: 'mcp',
      label: 'MCP Registry',
      color: '#7983F5',
      share: 14,
      role: 'Open Tool Protocol',
      detail: 'Discover public servers from registry.modelcontextprotocol.io or connect self-hosted Streamable HTTP MCP endpoints.',
      metric: 'JSON-RPC 2.0'
    },
    {
      id: 'ollama',
      label: 'Ollama / vLLM',
      color: '#5C5E66',
      share: 12,
      role: 'Open-Source LLMs',
      detail: 'Zero-key inference via local EmbedRoute chat, Ollama, llama.cpp, LM Studio, or any OpenAI-compatible open-source server.',
      metric: 'No BYOK'
    },
    {
      id: 'hitl',
      label: 'HITL & RBAC',
      color: '#313338',
      share: 10,
      role: 'Security Boundary',
      detail: 'Single-use Redis WebSocket tickets, rotatable invite codes, AST sandbox checks, and org-scoped tool approvals.',
      metric: 'tenant-isolated'
    }
  ];

  private scope: ReturnType<typeof createScope> | null = null;
  private rafId: number | null = null;
  private copyTimer: ReturnType<typeof setTimeout> | null = null;
  private pointerX = 0;
  private pointerY = 0;
  private smoothX = 0;
  private smoothY = 0;
  private scrollContainer: HTMLElement | null = null;

  constructor(private router: Router) {}

  get activeChapter(): ChapterMeta {
    return this.chapters[this.activeChapterIndex] || this.chapters[0];
  }

  get selectedSegment(): RuntimeSegment {
    return this.runtimeSegments.find((s) => s.id === this.selectedSegmentId) || this.runtimeSegments[0];
  }

  get cadLineOffset(): number {
    return Math.max(0, 1000 - this.cadProgress * 1350);
  }

  get cadPlayheadMs(): string {
    return String(Math.round(this.cadProgress * 1059)).padStart(4, '0');
  }

  get cadTilt(): number {
    return -10 + this.cadProgress * 20;
  }

  get cadPct(): number {
    return Math.round(this.cadProgress * 100);
  }

  get modVramGb(): string {
    return (2.0 - this.modProgress * 1.15).toFixed(2);
  }

  get modBarScale(): number {
    return Math.max(0.42, 1 - this.modProgress * 0.56);
  }

  ngAfterViewInit(): void {
    this.startDialCanvas();
    this.initAnimeScrollChoreography();
    this.bindCadScroll();
  }

  private bindCadScroll(): void {
    const updateSections = () => {
      const vh = window.innerHeight;
      const cadEl = this.cadSection?.nativeElement;
      if (cadEl) {
        const rect = cadEl.getBoundingClientRect();
        this.cadProgress = Math.min(1, Math.max(0, (vh - rect.top) / (rect.height + vh * 0.25)));
      }
      const modEl = this.modulesSection?.nativeElement;
      if (modEl) {
        const rect = modEl.getBoundingClientRect();
        this.modProgress = Math.min(1, Math.max(0, (vh - rect.top) / (rect.height + vh * 0.25)));
      }
    };
    const target = this.scrollContainer || window;
    target.addEventListener('scroll', updateSections, { passive: true });
    updateSections();
    this.cadCleanup = () => target.removeEventListener('scroll', updateSections);
  }

  private cadCleanup: (() => void) | null = null;

  ngOnDestroy(): void {
    if (this.copyTimer) clearTimeout(this.copyTimer);
    if (this.rafId !== null) cancelAnimationFrame(this.rafId);
    if (this.cadCleanup) this.cadCleanup();
    if (this.scope) this.scope.revert();
  }

  @HostListener('mousemove', ['$event'])
  onMouseMove(event: MouseEvent): void {
    this.pointerX = (event.clientX / Math.max(1, window.innerWidth) - 0.5) * 2;
    this.pointerY = (event.clientY / Math.max(1, window.innerHeight) - 0.5) * 2;
  }

  private initAnimeScrollChoreography(): void {
    const root = this.rootEl?.nativeElement;
    const track = this.scrollTrack?.nativeElement;
    if (!root || !track) return;

    this.scrollContainer = document.querySelector('main') as HTMLElement | null;

    this.scope = createScope({ root }).add(() => {
      // Initial crisp hero stagger entrance
      animate('.hero-in', {
        y: [22, 0],
        opacity: [0.001, 1],
        duration: 680,
        delay: stagger(90),
        ease: 'out(4)'
      });

      // Master scroll-linked timeline driving the pinned sculptural Core through ALL 5 chapters
      const tl = createTimeline({
        defaults: { ease: 'inOut(2)' },
        autoplay: onScroll({
          container: this.scrollContainer || undefined,
          target: track,
          enter: 'top top',
          leave: 'bottom bottom',
          sync: 0.75,
          onUpdate: (self: any) => {
            const p = Math.min(1, Math.max(0, Number(self.progress || 0)));
            this.scrollProgress = p;
            this.showScrubber = p > 0.04;
            this.activeChapterIndex = Math.min(
              this.chapters.length - 1,
              Math.floor(p * this.chapters.length)
            );
          }
        })
      });

      // --- 01 HERO -> 02 HARNESS & AUDIT (0..2200ms) ---
      tl.add('.ch-hero', { opacity: [1, 0], y: [0, -64], duration: 850 }, 180)
        .add('.hero-bottom-bar', { opacity: [1, 0], y: [0, 36], duration: 700 }, 120)
        .add('.morph-core', {
          x: ['21vw', '-21vw'],
          scale: [1, 1.04],
          rotateZ: [0, 68],
          duration: 1650
        }, 200)
        .add('.ring-ext-1', { scale: [1, 1.22], opacity: [0.35, 1], duration: 1400 }, 400)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { rotateZ: [0, -68], duration: 1650 }, 200)
        .add('.sat-sha', { x: [0, -18], y: [0, -16], opacity: [0.2, 1], scale: [0.75, 1.05], duration: 1200 }, 500)
        .add('.ch-harness', { opacity: [0, 1], y: [56, 0], duration: 1000 }, 900)
        .add('.ch-harness', { opacity: [1, 0], y: [0, -56], duration: 750 }, 2150)

        // --- 02 HARNESS -> 03 HYBRID RAG (2200..4200ms) ---
        .add('.morph-core', {
          x: ['-21vw', '19vw'],
          scale: [1.04, 1.06],
          rotateZ: [68, 140],
          duration: 1600
        }, 2200)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { rotateZ: [-68, -140], duration: 1600 }, 2200)
        .add('.sat-rag', { x: [0, 32], y: [0, -24], opacity: [0.2, 1], scale: [0.7, 1.02], duration: 1200 }, 2400)
        .add('.ch-rag', { opacity: [0, 1], y: [56, 0], duration: 950 }, 2850)
        .add('.ch-rag', { opacity: [1, 0], y: [0, -56], duration: 750 }, 4150)

        // --- 03 RAG -> 04 MCP & SANDBOX (4200..6200ms) ---
        .add('.morph-core', {
          x: ['19vw', '-21vw'],
          rotateZ: [140, 218],
          scale: [1.06, 0.96],
          duration: 1600
        }, 4200)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { rotateZ: [-140, -218], duration: 1600 }, 4200)
        .add('.ring-ext-2', { scale: [1, 1.24], opacity: [0.2, 0.9], duration: 1300 }, 4350)
        .add('.sat-mcp', { x: [0, -14], y: [0, -10], opacity: [0.2, 1], scale: [0.7, 1.0], duration: 1200 }, 4400)
        .add('.sat-gpu', { x: [0, 18], y: [0, -8], opacity: [0.2, 1], duration: 1200 }, 4500)
        .add('.ch-mcp', { opacity: [0, 1], y: [56, 0], duration: 950 }, 4800)
        .add('.ch-mcp', { opacity: [1, 0], y: [0, -56], duration: 750 }, 6150)

        // --- 04 MCP -> 05 EMBEDROUTE GPU (Crisp Light Slate #F2F3F5 flip!) (6200..8200ms) ---
        .add('.stage-pin', {
          backgroundColor: ['#1E1F22', '#F2F3F5'],
          color: ['#F2F3F5', '#060607'],
          duration: 1200
        }, 6200)
        .add('.morph-core', {
          x: ['-21vw', '22vw'],
          rotateZ: [218, 300],
          scale: [0.96, 1.02],
          duration: 1600
        }, 6200)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { rotateZ: [-218, -300], duration: 1600 }, 6200)
        .add('.ring-ext-1', { scale: [1.22, 1.08], duration: 1200 }, 6300)
        .add('.ring-ext-2', { scale: [1.24, 1.12], duration: 1200 }, 6300)
        .add('.ch-gpu', { opacity: [0, 1], y: [56, 0], duration: 950 }, 6700)
        .add('.ch-gpu', { opacity: [1, 0], y: [0, -52], duration: 750 }, 8100)

        // --- 05 GPU -> 06 DEPLOY (Snap rings back together at center!) (8200..10000ms) ---
        .add('.stage-pin', {
          backgroundColor: ['#F2F3F5', '#1E1F22'],
          color: ['#060607', '#F2F3F5'],
          duration: 1100
        }, 8150)
        .add('.morph-core', {
          x: ['22vw', '0vw'],
          y: ['0vh', '-4vh'],
          rotateZ: [300, 360],
          scale: [1.02, 0.72],
          opacity: [1, 0.42],
          duration: 1450
        }, 8200)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { rotateZ: [-300, -360], duration: 1450 }, 8200)
        .add('.ring-ext-1', { scale: [1.08, 1], opacity: [1, 0.45], duration: 1200 }, 8250)
        .add('.ring-ext-2', { scale: [1.12, 1], opacity: [0.9, 0.25], duration: 1200 }, 8250)
        .add('.sat-rag, .sat-mcp, .sat-gpu, .sat-sha', { x: 0, y: 0, opacity: 0.3, scale: 0.85, duration: 1100 }, 8250)
        .add('.ch-deploy', { opacity: [0, 1], y: [46, 0], duration: 950 }, 8750);
    });
  }

  private startDialCanvas(): void {
    const canvas = this.dialCanvas?.nativeElement;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const size = 480;
    canvas.width = size * dpr;
    canvas.height = size * dpr;
    ctx.scale(dpr, dpr);

    const cx = size / 2;
    const cy = size / 2;
    const ringColors = ['#5865F2', '#7983F5', '#4752C4', '#949BA4', '#5865F2', '#23A55A'];

    const draw = (now: number) => {
      const t = now * 0.001;
      const p = this.scrollProgress;
      this.smoothX += (this.pointerX - this.smoothX) * 0.06;
      this.smoothY += (this.pointerY - this.smoothY) * 0.06;

      ctx.clearRect(0, 0, size, size);

      // 3D cylindrical housing reacting to both pointer and scroll chapter
      const tiltX = this.smoothX * 14;
      const tiltY = this.smoothY * 12 - 34;
      for (let i = 8; i >= 1; i--) {
        const f = i / 8;
        ctx.beginPath();
        ctx.arc(cx + tiltX * f, cy + tiltY * f, 184 - i * 3.5, 0, Math.PI * 2);
        const shade = 20 + (8 - i) * 3;
        ctx.fillStyle = `rgb(${shade}, ${shade - 1}, ${shade - 2})`;
        ctx.fill();
        ctx.strokeStyle = i % 2 === 0 ? 'rgba(255,140,80,0.14)' : 'rgba(246,244,242,0.06)';
        ctx.lineWidth = 1.1;
        ctx.stroke();
      }

      const outerR = 186;
      ctx.beginPath();
      ctx.arc(cx, cy, outerR, 0, Math.PI * 2);
      ctx.fillStyle = '#0d0d0c';
      ctx.fill();
      ctx.strokeStyle = '#3a3836';
      ctx.lineWidth = 2;
      ctx.stroke();

      // 6 glowing segmented arcs reacting to scroll rotation
      const segSpan = (Math.PI * 2) / ringColors.length;
      const rotOffset = -Math.PI / 2 + t * 0.14 + p * Math.PI * 1.5;
      for (let s = 0; s < ringColors.length; s++) {
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, outerR - 8, rotOffset + s * segSpan + 0.06, rotOffset + (s + 1) * segSpan - 0.06);
        ctx.strokeStyle = ringColors[s];
        ctx.lineWidth = 3.5;
        ctx.lineCap = 'round';
        ctx.shadowColor = ringColors[s];
        ctx.shadowBlur = 12;
        ctx.stroke();
        ctx.restore();
      }

      // 120 radial bezel ticks tinted by active chapter accent!
      const accent = this.activeChapter.accent;
      for (let i = 0; i < 120; i++) {
        const a = (i / 120) * Math.PI * 2;
        const maj = i % 10 === 0;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * (outerR - 20), cy + Math.sin(a) * (outerR - 20));
        ctx.lineTo(cx + Math.cos(a) * (outerR - (maj ? 33 : 27)), cy + Math.sin(a) * (outerR - (maj ? 33 : 27)));
        ctx.strokeStyle = accent;
        ctx.globalAlpha = maj ? 0.85 : 0.25;
        ctx.lineWidth = maj ? 1.5 : 1;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      // Inner CRT lens glass
      const glassR = outerR - 40;
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, glassR, 0, Math.PI * 2);
      ctx.clip();

      const grad = ctx.createRadialGradient(cx - 28, cy - 36, 10, cx, cy, glassR);
      grad.addColorStop(0, '#221818');
      grad.addColorStop(0.65, '#111010');
      grad.addColorStop(1, '#070706');
      ctx.fillStyle = grad;
      ctx.fillRect(cx - glassR, cy - glassR, glassR * 2, glassR * 2);

      // Scanlines
      ctx.strokeStyle = accent;
      ctx.globalAlpha = 0.16;
      ctx.lineWidth = 1;
      for (let y = cy - glassR + 4; y < cy + glassR; y += 5) {
        if (Math.abs(y - cy) / glassR > 0.72) continue;
        ctx.beginPath();
        ctx.moveTo(cx - glassR * 0.84, y);
        ctx.lineTo(cx + glassR * 0.84, y);
        ctx.stroke();
      }
      ctx.globalAlpha = 1;

      // Chapter-specific optical visualizer inside the lens (mirrors animejs.com!)
      const ch = this.activeChapterIndex;
      if (ch === 1) {
        // 02 HARNESS: 3 rotating chronograph sub-dials + sweep hand
        const dials = [
          { dx: -44, dy: 16, lbl: 'HOOK', sp: 1.8 },
          { dx: 44, dy: 16, lbl: 'TOOL', sp: -2.2 },
          { dx: 0, dy: -46, lbl: 'LOOP', sp: 2.5 }
        ];
        for (const dl of dials) {
          const x = cx + dl.dx;
          const y = cy + dl.dy;
          ctx.beginPath();
          ctx.arc(x, y, 26, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(88,101,242,0.55)';
          ctx.lineWidth = 1.4;
          ctx.stroke();
          const ang = -Math.PI / 2 + t * dl.sp + p * 8;
          ctx.beginPath();
          ctx.moveTo(x, y);
          ctx.lineTo(x + Math.cos(ang) * 19, y + Math.sin(ang) * 19);
          ctx.strokeStyle = '#5865F2';
          ctx.lineWidth = 2;
          ctx.stroke();
          ctx.fillStyle = '#B5BAC1';
          ctx.font = '700 8px monospace';
          ctx.textAlign = 'center';
          ctx.fillText(dl.lbl, x, y + 17);
        }
        const sa = -Math.PI / 2 + t * 1.1 + p * Math.PI * 4;
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(cx + Math.cos(sa) * (glassR - 30), cy + Math.sin(sa) * (glassR - 30));
        ctx.strokeStyle = '#F6F4F2';
        ctx.lineWidth = 1.8;
        ctx.stroke();
      } else if (ch === 2) {
        // 03 HYBRID RAG: 9x9 radial pulsing dot matrix
        for (let r = 0; r < 9; r++) {
          for (let c = 0; c < 9; c++) {
            const dist = Math.hypot(r - 4, c - 4);
            const wave = Math.sin(dist * 0.9 - t * 3.8 - p * 12);
            const rad = 2.4 + (wave * 0.5 + 0.5) * 4.2;
            const px = cx + (c - 4) * 21;
            const py = cy + (r - 4) * 21;
            ctx.beginPath();
            ctx.arc(px, py, rad, 0, Math.PI * 2);
            ctx.fillStyle = wave > 0.3 ? '#23A55A' : accent;
            ctx.globalAlpha = Math.max(0.25, 1 - dist / 6.2);
            ctx.fill();
          }
        }
        ctx.globalAlpha = 1;
      } else if (ch === 3) {
        // 04 MCP: HUD crosshair + orbiting tool probes
        ctx.strokeStyle = 'rgba(255,255,255,0.16)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(cx - glassR + 24, cy);
        ctx.lineTo(cx + glassR - 24, cy);
        ctx.moveTo(cx, cy - glassR + 24);
        ctx.lineTo(cx, cy + glassR - 24);
        ctx.stroke();
        ctx.beginPath();
        ctx.arc(cx, cy, 86, 0, Math.PI * 2);
        ctx.setLineDash([4, 6]);
        ctx.strokeStyle = accent;
        ctx.stroke();
        ctx.setLineDash([]);
        for (let k = 0; k < 3; k++) {
          const ang = t * 1.4 + p * 6 + (k * Math.PI * 2) / 3;
          const px = cx + Math.cos(ang) * 86;
          const py = cy + Math.sin(ang) * 86;
          ctx.beginPath();
          ctx.arc(px, py, 8, 0, Math.PI * 2);
          ctx.fillStyle = k === 0 ? '#23A55A' : '#5865F2';
          ctx.shadowColor = ctx.fillStyle;
          ctx.shadowBlur = 12;
          ctx.fill();
          ctx.shadowBlur = 0;
        }
      } else if (ch >= 4) {
        // 05/06 GPU & DEPLOY: Concentric rotating contour arcs
        for (let k = 0; k < 6; k++) {
          const rr = 28 + k * 19;
          const a0 = t * (k % 2 === 0 ? 0.9 : -0.7) + k * 0.8 + p * 4;
          ctx.beginPath();
          ctx.arc(cx, cy, rr, a0, a0 + Math.PI * 1.25);
          ctx.strokeStyle = k % 2 === 0 ? '#23A55A' : '#5865F2';
          ctx.lineWidth = k === 0 ? 3 : 1.6;
          ctx.lineCap = 'round';
          ctx.stroke();
        }
      } else {
        // 01 CORE: Morphing spring dot waveform
        const dots = 28;
        const waveLeft = cx - glassR * 0.66;
        const waveW = glassR * 1.32;
        const phase = (t * 0.62) % 1;
        for (let d = 0; d < dots; d++) {
          const u = d / (dots - 1);
          const x = waveLeft + u * waveW;
          const springCurve = 1 - Math.exp(-5.4 * u) * Math.cos(1.6 * u);
          const sineWave = 0.5 + 0.38 * Math.sin(u * Math.PI * 3 - t * 3.2);
          const blend = Math.min(1, Math.max(0, Math.sin(p * Math.PI)));
          const yNorm = springCurve * (1 - blend) + sineWave * blend;
          const y = cy + glassR * 0.4 - yNorm * glassR * 0.68;
          const pulse = Math.max(0, 1 - Math.abs(u - phase) * 5);

          ctx.beginPath();
          ctx.arc(x, y, 2.6 + pulse * 1.8, 0, Math.PI * 2);
          ctx.fillStyle = accent;
          ctx.shadowColor = accent;
          ctx.shadowBlur = 4 + pulse * 14;
          ctx.fill();
        }
        ctx.shadowBlur = 0;
      }

      // Live chapter readout inside lens bezel
      ctx.fillStyle = 'rgba(246,244,242,0.72)';
      ctx.font = '700 10px monospace';
      ctx.textAlign = 'center';
      ctx.fillText(`${this.activeChapter.num} / ${this.activeChapter.label}`, cx, cy + glassR - 22);

      // Glass glare arc
      ctx.beginPath();
      ctx.ellipse(cx - 20, cy - 96, 108, 52, -0.18, 0.2, Math.PI - 0.2);
      ctx.fillStyle = 'rgba(246, 244, 242, 0.065)';
      ctx.fill();
      ctx.restore();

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

  jumpToChapter(index: number): void {
    if (!this.scrollContainer || !this.scrollTrack) return;
    const track = this.scrollTrack.nativeElement;
    const max = Math.max(0, track.offsetHeight - this.scrollContainer.clientHeight);
    const ratio = index / Math.max(1, this.chapters.length - 1);
    this.scrollContainer.scrollTo({ top: max * ratio, behavior: 'smooth' });
  }

  goToLogin(): void {
    this.router.navigate(['/login']);
  }
}
