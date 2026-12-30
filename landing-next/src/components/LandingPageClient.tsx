'use client';

import React, { useEffect, useRef, useState } from 'react';
import { animate, stagger } from 'animejs';
import LensEngine from './LensEngine';
import CadToolboxSection from './CadToolboxSection';
import ModulesExplodedSection from './ModulesExplodedSection';
import TickScrubber from './TickScrubber';

interface Chapter {
  id: string;
  title: string;
  subtitle: string;
  links: string[];
  code: string;
  accent: string;
}

const CHAPTERS: Chapter[] = [
  {
    id: 'harness',
    title: 'Agent Harness & Audit Chain',
    subtitle: 'Every hook, skill load, RAG lookup, LLM step, and tool execution writes an immutable SHA-256 hash-chained span.',
    links: ['TAMPER-PROOF ROOT_HASH', 'DOOM-LOOP CIRCUIT BREAKER', 'ONE-CLICK VERIFY API'],
    code: `verify_chain(spans)\n// -> { valid: true, verified: 12 }\n// root: 9f4c...a8e2`,
    accent: '#5865F2',
  },
  {
    id: 'rag',
    title: 'Hybrid Vector + BM25 RAG',
    subtitle: 'Fuse pgvector HNSW dense retrieval with PostgreSQL full-text search via Reciprocal Rank Fusion and EmbedRoute reranking.',
    links: ['MULTI-TENANT ISOLATION', 'RECIPROCAL RANK FUSION', 'INLINE SOURCE CITATIONS'],
    code: `rrf = reciprocal_rank_fusion(\n  dense_hnsw, lexical_bm25, k=60\n)`,
    accent: '#23A55A',
  },
  {
    id: 'compiler',
    title: 'Graph Execution Compiler',
    subtitle: 'Wire agents, routers, tools, and loop guards on one visual SVG canvas. Test runs stream live node highlights over WebSocket.',
    links: ['TOPOLOGICAL BFS PLAN', 'EXPORT MNEMOS-PACK.JSON', 'LIVE NODE GLOW TRACE'],
    code: `plan = compile_graph_json(graph)\nemit_node("llm", "active")`,
    accent: '#5865F2',
  },
  {
    id: 'hooks',
    title: 'Progressive Skills & Hooks',
    subtitle: 'Inject markdown skills dynamically on keyword match. Redact PII or block policy violations inside before_model hooks.',
    links: ['BEFORE / AFTER MODEL HOOKS', 'KEYWORD SKILL INJECTION', 'LIVE REDIS CANCEL FLAG'],
    code: `if redis.exists(f"cancel_{id}"):\n  raise LoopGuardTripped("cancelled")`,
    accent: '#F0B232',
  },
  {
    id: 'mcp',
    title: 'MCP Registry & AST Sandbox',
    subtitle: 'Discover public Streamable HTTP servers from the official MCP Registry, test JSON tools live, and sandbox Python code with HITL.',
    links: ['OFFICIAL MCP REGISTRY', 'INTERACTIVE TRY-TOOL RUNNER', 'FERNET-ENCRYPTED HEADERS'],
    code: `POST /mcp/servers/{id}/call\n{"tool":"search","args":{}}`,
    accent: '#23A55A',
  },
  {
    id: 'triggers',
    title: 'Webhooks, Streaming & Zero-CUDA',
    subtitle: 'Trigger agents from HMAC-signed webhooks or cron schedules, stream SSE tokens live, and run quantized LLMs without CUDA.',
    links: ['X-MNEMOS-SIGNATURE HMAC', 'SSE TOKEN STREAMING', 'OLLAMA Q4_K + EMBEDROUTE'],
    code: `POST /webhooks/{trigger_id}\nX-Mnemos-Signature: sha256=...`,
    accent: '#5865F2',
  },
];

const MOSAIC_BADGES = [
  'SHA-256 CHAIN',
  'HYBRID RAG',
  'MCP 2.0',
  'AST SANDBOX',
  'GRAPH COMPILER',
  'LOOP GUARD',
  'PROGRESSIVE SKILLS',
  'LIFECYCLE HOOKS',
  'HMAC WEBHOOKS',
  'SSE STREAMING',
  'REDIS CANCEL',
  'MNEMOS-PACK',
  'LOCAL DEV AUTH',
  'EMBEDROUTE WGPU',
  'OLLAMA Q4_K',
  'PGVECTOR HNSW',
  'BM25 FTS',
  'CELERY GPU QUEUE',
  'HITL APPROVALS',
  'TENANT RBAC',
];

const APP_ORIGIN = 'http://localhost:4200';

export default function LandingPageClient() {
  const trackRef = useRef<HTMLDivElement>(null);
  const [stageProgress, setStageProgress] = useState(0);
  const [copied, setCopied] = useState(false);

  // Initial Anime.js hero stagger entrance
  useEffect(() => {
    animate('.hero-stagger', {
      y: [22, 0],
      opacity: [0, 1],
      duration: 680,
      delay: stagger(75),
      ease: 'out(4)',
    });
  }, []);

  // Smooth scroll listener driving the pinned optical lens stage
  useEffect(() => {
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const el = trackRef.current;
        if (!el) return;
        const rect = el.getBoundingClientRect();
        const total = rect.height - window.innerHeight;
        if (total <= 0) return;
        const p = Math.min(1, Math.max(0, -rect.top / total));
        setStageProgress(p);
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);

  const totalChapters = CHAPTERS.length;
  const scaled = stageProgress * totalChapters;
  const chapterIndex = Math.min(totalChapters - 1, Math.floor(scaled));
  const localProgress = Math.min(1, Math.max(0, scaled - chapterIndex));
  const activeChapter = CHAPTERS[chapterIndex];

  const handleJump = (idx: number) => {
    const el = trackRef.current;
    if (!el) return;
    const top = el.offsetTop;
    const total = el.offsetHeight - window.innerHeight;
    const targetY = top + (idx / totalChapters + 0.02) * total;
    window.scrollTo({ top: targetY, behavior: 'smooth' });
  };

  const handleCopyCli = () => {
    navigator.clipboard?.writeText('docker compose up -d').then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    });
  };

  return (
    <div className="min-h-screen bg-[#18191C] text-[#F2F3F5]">
      {/* 1. BLENDED TOP HEADER (mirrors animejs.com 72px header) */}
      <header className="relative z-30 h-[72px] w-full max-w-[1500px] mx-auto px-5 md:px-10 flex items-center justify-between">
        <a href="#intro" className="inline-flex items-baseline gap-1 font-extrabold text-[1.4rem] tracking-[-0.04em] text-[#F2F3F5] no-underline">
          <span>mnemos</span>
          <span className="inline-block w-2 h-2 rounded-[2px] bg-[#5865F2] -translate-y-2.5" />
          <span className="ml-2 font-mono text-[11px] font-medium text-[#949BA4]">2.0</span>
        </a>

        <nav className="hidden md:flex items-center gap-6 font-mono text-xs tracking-wide text-[#B5BAC1]" aria-label="Primary">
          <a href="#toolbox" className="hover:text-[#F2F3F5] transition-colors">Builder</a>
          <a href="#engine-stage" className="hover:text-[#F2F3F5] transition-colors">Engine</a>
          <a href="#modules" className="hover:text-[#F2F3F5] transition-colors">Runtime</a>
          <a href={`${APP_ORIGIN}/mcp`} className="hover:text-[#F2F3F5] transition-colors">MCP Registry</a>
          <a href="https://github.com/Priyanshu-Aggarwal8/mnemos-ai" target="_blank" rel="noopener noreferrer" className="hover:text-[#F2F3F5] transition-colors">GitHub</a>
        </nav>

        <div className="flex items-center gap-2.5">
          <a
            href={`${APP_ORIGIN}/workspace`}
            className="px-4 py-2 rounded-md bg-[#5865F2] hover:bg-[#4752C4] text-white font-mono text-xs font-semibold tracking-wider uppercase transition-colors"
          >
            Open Workspace →
          </a>
        </div>
      </header>

      {/* 2. HERO SECTION (#intro) */}
      <section
        id="intro"
        className="relative min-h-[calc(100dvh-72px)] w-full grid-backdrop flex flex-col justify-center overflow-hidden"
      >
        <div className="max-w-[1500px] w-full mx-auto px-5 md:px-10 py-10 grid grid-cols-1 lg:grid-cols-[minmax(0,520px)_minmax(0,1fr)] gap-10 items-center">
          {/* Left Copy */}
          <div className="space-y-6 z-10">
            <span className="hero-stagger inline-flex items-center gap-2 px-3 py-1 rounded-full bg-[#2B2D31] border border-white/10 font-mono text-[11px] font-semibold uppercase tracking-[0.1em] text-[#B5BAC1]">
              <span className="w-1.5 h-1.5 rounded-full bg-[#23A55A]" />
              Local-First · Zero-CUDA · Multi-Tenant
            </span>

            <h1 className="hero-stagger text-[2.75rem] sm:text-[3.75rem] lg:text-[4.25rem] font-extrabold tracking-[-0.035em] leading-[0.94] text-[#F2F3F5]">
              Agent engine for your GPU.
            </h1>

            <p className="hero-stagger text-base md:text-lg text-[#B5BAC1] max-w-[26rem] leading-relaxed">
              Build visual agent graphs, enforce hooks and loop guards, discover MCP tools, and verify every action with a SHA-256 audit chain. No proprietary API keys.
            </p>

            {/* Copyable CLI + Learn more cluster */}
            <div className="hero-stagger flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                onClick={handleCopyCli}
                className="group inline-flex items-center gap-3 px-4 py-2.5 rounded-md bg-[#2B2D31] hover:bg-[#313338] border border-white/10 font-mono text-xs text-[#F2F3F5] transition-colors"
                aria-label="Copy docker compose command"
              >
                <span className="text-[#949BA4]">$</span>
                <span>docker compose up -d</span>
                <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-[#18191C] text-[#5865F2]">
                  {copied ? 'COPIED' : 'COPY'}
                </span>
              </button>

              <a
                href="#toolbox"
                className="inline-flex items-center gap-2 px-4 py-2.5 rounded-md border border-white/15 hover:bg-white/5 font-mono text-xs font-semibold text-[#F2F3F5] transition-colors"
              >
                Explore Engine ↓
              </a>
            </div>
          </div>

          {/* Right/Center Hero Optical Lens Assembly */}
          <div className="hero-stagger flex justify-center lg:justify-end">
            <LensEngine stageProgress={0.12} chapterIndex={0} localProgress={0.4} />
          </div>
        </div>

        {/* Bottom Micro Metadata Strip */}
        <div className="max-w-[1500px] w-full mx-auto px-5 md:px-10 pb-8 pt-4 flex flex-wrap items-center justify-between gap-4 font-mono text-[11px] uppercase tracking-[0.1em] text-[#949BA4]">
          <span>EmbedRoute wgpu · Ollama q4_k · pgvector HNSW</span>
          <span className="text-[#B5BAC1]">MIT Open Source · Scroll to inspect ⌄</span>
        </div>
      </section>

      {/* 3. LIGHT-MODE CAD TOOLBOX SECTION (#toolbox) */}
      <CadToolboxSection />

      {/* 4. MASTER PINNED OPTICAL LENS STAGE (~540vh — replicates animejs.com .engine-track) */}
      <section ref={trackRef} id="engine-stage" className="relative h-[540vh] bg-[#18191C] dot-backdrop">
        <div className="sticky top-0 h-[100dvh] w-full overflow-hidden flex items-center">
          <div className="max-w-[1500px] w-full mx-auto px-5 md:px-10 grid grid-cols-1 lg:grid-cols-[minmax(0,360px)_minmax(0,1fr)_310px] gap-8 items-center">
            {/* LEFT: Active Chapter Narrative + Hairline Divider + Sub-links */}
            <div className="space-y-4 z-10 order-2 lg:order-1">
              <div className="font-mono text-[11px] font-semibold uppercase tracking-[0.14em]" style={{ color: activeChapter.accent }}>
                Chapter 0{chapterIndex + 1} / 0{totalChapters}
              </div>

              <h2 className="text-[1.9rem] sm:text-[2.4rem] md:text-[2.75rem] font-extrabold tracking-[-0.03em] leading-[0.98] text-[#F2F3F5]">
                {activeChapter.title}
              </h2>

              <p className="text-sm md:text-base text-[#B5BAC1] leading-relaxed">
                {activeChapter.subtitle}
              </p>

              {/* Animated scaleX hairline divider */}
              <div className="h-px w-full bg-white/10 overflow-hidden my-3">
                <div
                  className="h-full origin-left"
                  style={{
                    backgroundColor: activeChapter.accent,
                    transform: `scaleX(${Math.max(0.08, localProgress)})`,
                    transition: 'transform 80ms linear, background-color 260ms ease',
                  }}
                />
              </div>

              <ul className="space-y-1.5 font-mono text-[11px] tracking-[0.06em] text-[#949BA4]">
                {activeChapter.links.map((item) => (
                  <li key={item} className="flex items-center gap-2">
                    <span style={{ color: activeChapter.accent }}>→</span>
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            {/* CENTER: Pinned Optical Lens */}
            <div className="flex justify-center order-1 lg:order-2">
              <LensEngine
                stageProgress={stageProgress}
                chapterIndex={chapterIndex}
                localProgress={localProgress}
              />
            </div>

            {/* RIGHT: Persistent Tick-Mark Ruler Scrubber + Contextual Code Card */}
            <div className="hidden lg:flex justify-end order-3 z-10">
              <TickScrubber
                chapterIndex={chapterIndex}
                chapterTitle={activeChapter.id}
                codeSnippet={activeChapter.code}
                stageProgress={stageProgress}
                totalChapters={totalChapters}
                onJump={handleJump}
              />
            </div>
          </div>
        </div>
      </section>

      {/* 5. LIGHT-MODE MODULAR ZERO-CUDA STACK BREAKDOWN (#modules) */}
      <ModulesExplodedSection />

      {/* 6. GET STARTED CLOSING CTA OVER AMBIENT MOSAIC GRID (#get-started) */}
      <section id="get-started" className="relative py-24 md:py-32 px-5 bg-[#18191C] overflow-hidden">
        {/* Ambient grayscale capability mosaic with top/bottom masks */}
        <div
          className="absolute inset-0 pointer-events-none flex flex-wrap content-center justify-center gap-3 p-6 opacity-20"
          aria-hidden="true"
        >
          {MOSAIC_BADGES.map((label) => (
            <div
              key={label}
              className="px-5 py-6 rounded-lg border border-white/15 bg-[#2B2D31] font-mono text-xs tracking-[0.12em] text-[#B5BAC1]"
            >
              {label}
            </div>
          ))}
        </div>
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            background: 'linear-gradient(to bottom, #18191C 0%, transparent 28%, transparent 72%, #18191C 100%)',
          }}
        />

        {/* Floating Start Card */}
        <div className="relative z-10 max-w-[600px] mx-auto rounded-2xl border border-white/15 bg-[#1E1F22]/95 backdrop-blur-md shadow-[0_30px_80px_rgba(0,0,0,0.65)] overflow-hidden">
          <div className="h-1 w-full bg-[#5865F2]" />
          <div className="p-8 md:p-10 space-y-6 text-center">
            <div className="font-extrabold text-xl tracking-[-0.04em]">
              mnemos<span className="text-[#5865F2]">.</span>
            </div>
            <h2 className="text-[2.25rem] md:text-[3rem] font-extrabold tracking-[-0.03em] leading-[1]">
              Start orchestrating.
            </h2>
            <p className="text-sm md:text-base text-[#B5BAC1] max-w-[26rem] mx-auto">
              Spin up PostgreSQL with pgvector, Redis, FastAPI, Celery, EmbedRoute, and the Angular studio locally with zero paid cloud keys.
            </p>

            <button
              type="button"
              onClick={handleCopyCli}
              className="w-full max-w-[360px] mx-auto flex items-center justify-between px-4 py-2.5 rounded-md bg-[#18191C] border border-white/10 font-mono text-xs text-[#F2F3F5] hover:border-[#5865F2] transition-colors"
            >
              <span><span className="text-[#949BA4]">$</span> docker compose up -d</span>
              <span className="text-[#5865F2] font-semibold">{copied ? 'COPIED' : 'COPY'}</span>
            </button>

            <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
              <a
                href={`${APP_ORIGIN}/workspace`}
                className="px-5 py-2.5 rounded-md bg-[#5865F2] hover:bg-[#4752C4] text-white font-mono text-xs font-semibold uppercase tracking-wider transition-colors"
              >
                Open Workspace →
              </a>
              <a
                href={`${APP_ORIGIN}/mcp`}
                className="px-5 py-2.5 rounded-md border border-white/15 hover:bg-white/5 text-[#F2F3F5] font-mono text-xs font-semibold uppercase tracking-wider transition-colors"
              >
                Discover MCP Servers
              </a>
            </div>
          </div>
        </div>
      </section>

      {/* 7. CLEAN 3-COLUMN SITE FOOTER */}
      <footer className="border-t border-white/10 bg-[#18191C]">
        <div className="max-w-[1500px] mx-auto px-5 md:px-10 py-14 grid grid-cols-1 md:grid-cols-[minmax(0,1.4fr)_repeat(3,minmax(0,1fr))] gap-10">
          <div className="space-y-3">
            <div className="inline-flex items-baseline gap-1 font-extrabold text-xl tracking-[-0.04em]">
              <span>mnemos</span>
              <span className="inline-block w-2 h-2 rounded-[2px] bg-[#5865F2] -translate-y-2" />
            </div>
            <p className="text-sm text-[#949BA4] max-w-[18rem] leading-relaxed">
              Local-first, zero-CUDA, GPU-accelerated multi-tenant agent workspace.
            </p>
          </div>

          <div className="space-y-2.5">
            <h3 className="font-mono text-[11px] font-bold uppercase tracking-[0.1em] text-[#949BA4]">Platform</h3>
            <ul className="space-y-2 text-sm text-[#B5BAC1]">
              <li><a href={`${APP_ORIGIN}/workspace`} className="hover:text-[#F2F3F5]">Workspace</a></li>
              <li><a href={`${APP_ORIGIN}/mcp`} className="hover:text-[#F2F3F5]">MCP Registry</a></li>
              <li><a href={`${APP_ORIGIN}/agents/create`} className="hover:text-[#F2F3F5]">Visual Builder</a></li>
              <li><a href={`${APP_ORIGIN}/runs`} className="hover:text-[#F2F3F5]">Runs &amp; Triggers</a></li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <h3 className="font-mono text-[11px] font-bold uppercase tracking-[0.1em] text-[#949BA4]">Runtime</h3>
            <ul className="space-y-2 text-sm text-[#B5BAC1]">
              <li><a href={`${APP_ORIGIN}/settings`} className="hover:text-[#F2F3F5]">Local Runtimes</a></li>
              <li><a href="https://github.com/Priyanshu-Aggarwal8/EmbedRoute" target="_blank" rel="noopener noreferrer" className="hover:text-[#F2F3F5]">EmbedRoute</a></li>
              <li><a href="https://ollama.com" target="_blank" rel="noopener noreferrer" className="hover:text-[#F2F3F5]">Ollama</a></li>
            </ul>
          </div>

          <div className="space-y-2.5">
            <h3 className="font-mono text-[11px] font-bold uppercase tracking-[0.1em] text-[#949BA4]">Source</h3>
            <ul className="space-y-2 text-sm text-[#B5BAC1]">
              <li><a href="https://github.com/Priyanshu-Aggarwal8/mnemos-ai" target="_blank" rel="noopener noreferrer" className="hover:text-[#F2F3F5]">GitHub</a></li>
              <li><a href="#toolbox" className="hover:text-[#F2F3F5]">Visual Architecture</a></li>
              <li><a href="#modules" className="hover:text-[#F2F3F5]">Zero-CUDA Spec</a></li>
            </ul>
          </div>
        </div>

        <div className="border-t border-white/5">
          <div className="max-w-[1500px] mx-auto px-5 md:px-10 py-5 flex flex-wrap items-center justify-between gap-3 font-mono text-[11px] text-[#949BA4] uppercase tracking-[0.08em]">
            <span>© 2026 Mnemos AI — MIT License</span>
            <span>Next.js Static Export · Anime.js 5.1 · pgvector · MCP 2.0</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
