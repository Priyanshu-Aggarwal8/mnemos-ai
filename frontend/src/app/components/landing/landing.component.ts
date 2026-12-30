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

  readonly brandCopyright = BRAND_COPYRIGHT;
  readonly installCmd = 'docker compose up -d';
  copiedCmd = false;

  scrollProgress = 0;
  activeChapterIndex = 0;
  showScrubber = false;
  selectedSegmentId = 'embedroute';

  readonly chapters: ChapterMeta[] = [
    {
      id: 'hero',
      num: '01',
      label: 'CORE',
      accent: '#5865F2',
      snippet: `mnemos.boot({ runtime: "embedroute", cuda: false })`
    },
    {
      id: 'rag',
      num: '02',
      label: 'HYBRID RAG',
      accent: '#7983F5',
      snippet: `fused = reciprocal_rank_fusion(hnsw, bm25, k=60)`
    },
    {
      id: 'mcp',
      num: '03',
      label: 'MCP & SANDBOX',
      accent: '#949CF7',
      snippet: `info, tools = HttpMcpClient(url).discover_tools()`
    },
    {
      id: 'gpu',
      num: '04',
      label: 'EMBEDROUTE GPU',
      accent: '#23A55A',
      snippet: `POST /v1/embeddings  # 384d Vulkan/DX12/Metal`
    },
    {
      id: 'deploy',
      num: '05',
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

  ngAfterViewInit(): void {
    this.startDialCanvas();
    this.initAnimeScrollChoreography();
  }

  ngOnDestroy(): void {
    if (this.copyTimer) clearTimeout(this.copyTimer);
    if (this.rafId !== null) cancelAnimationFrame(this.rafId);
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

      // --- 01 HERO -> 02 HYBRID RAG (0..2500ms) ---
      tl.add('.ch-hero', { opacity: [1, 0], y: [0, -64], duration: 900 }, 200)
        .add('.hero-bottom-bar', { opacity: [1, 0], y: [0, 36], duration: 750 }, 150)
        .add('.morph-core', {
          x: ['21vw', '18vw'],
          scale: [1, 1.06],
          rotateZ: [0, 72],
          duration: 1800
        }, 200)
        .add('.ring-ext-1', { scale: [1, 1.24], opacity: [0.35, 1], duration: 1500 }, 500)
        .add('.sat-rag, .sat-mcp, .sat-gpu', { rotateZ: [0, -72], duration: 1800 }, 200)
        .add('.sat-rag', { x: [0, 32], y: [0, -24], opacity: [0.2, 1], scale: [0.7, 1.02], duration: 1400 }, 600)
        .add('.ch-rag', { opacity: [0, 1], y: [60, 0], duration: 1100 }, 1050)
        .add('.ch-rag', { opacity: [1, 0], y: [0, -60], duration: 850 }, 2550)

        // --- 02 RAG -> 03 MCP & SANDBOX (2500..5000ms) ---
        .add('.morph-core', {
          x: ['18vw', '-21vw'],
          rotateZ: [72, 195],
          scale: [1.06, 0.96],
          duration: 1800
        }, 2500)
        .add('.sat-rag, .sat-mcp, .sat-gpu', { rotateZ: [-72, -195], duration: 1800 }, 2500)
        .add('.ring-ext-2', { scale: [1, 1.38], opacity: [0.2, 0.95], duration: 1400 }, 2700)
        .add('.sat-mcp', { x: [0, -28], y: [0, 22], opacity: [0.2, 1], scale: [0.7, 1.04], duration: 1400 }, 2800)
        .add('.sat-gpu', { x: [0, 30], y: [0, 24], opacity: [0.2, 1], duration: 1300 }, 2900)
        .add('.ch-mcp', { opacity: [0, 1], y: [60, 0], duration: 1100 }, 3150)
        .add('.ch-mcp', { opacity: [1, 0], y: [0, -60], duration: 850 }, 4800)

        // --- 03 MCP -> 04 EMBEDROUTE GPU (Crisp Light Slate #F2F3F5 flip!) (5000..7500ms) ---
        .add('.stage-pin', {
          backgroundColor: ['#1E1F22', '#F2F3F5'],
          color: ['#F2F3F5', '#060607'],
          duration: 1400
        }, 4850)
        .add('.morph-core', {
          x: ['-21vw', '22vw'],
          rotateZ: [195, 300],
          scale: [0.96, 1.02],
          duration: 1800
        }, 4900)
        .add('.sat-rag, .sat-mcp, .sat-gpu', { rotateZ: [-195, -300], duration: 1800 }, 4900)
        .add('.ring-ext-1', { scale: [1.24, 1.12], duration: 1400 }, 5000)
        .add('.ring-ext-2', { scale: [1.38, 1.18], duration: 1400 }, 5000)
        .add('.ch-gpu', { opacity: [0, 1], y: [60, 0], duration: 1100 }, 5400)
        .add('.ch-gpu', { opacity: [1, 0], y: [0, -56], duration: 850 }, 7250)

        // --- 04 GPU -> 05 DEPLOY (Snap rings back together at center!) (7500..10000ms) ---
        .add('.stage-pin', {
          backgroundColor: ['#F2F3F5', '#1E1F22'],
          color: ['#060607', '#F2F3F5'],
          duration: 1300
        }, 7350)
        .add('.morph-core', {
          x: ['22vw', '0vw'],
          y: ['0vh', '-4vh'],
          rotateZ: [300, 360],
          scale: [1.02, 0.72],
          opacity: [1, 0.42],
          duration: 1700
        }, 7400)
        .add('.sat-rag, .sat-mcp, .sat-gpu', { rotateZ: [-300, -360], duration: 1700 }, 7400)
        .add('.ring-ext-1', { scale: [1.12, 1], opacity: [1, 0.45], duration: 1400 }, 7450)
        .add('.ring-ext-2', { scale: [1.18, 1], opacity: [0.95, 0.25], duration: 1400 }, 7450)
        .add('.sat-rag, .sat-mcp, .sat-gpu', { x: 0, y: 0, opacity: 0.3, scale: 0.85, duration: 1300 }, 7450)
        .add('.ch-deploy', { opacity: [0, 1], y: [50, 0], duration: 1100 }, 8100);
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

      // Morphing dot wave (shape shifts per scroll chapter!)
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
