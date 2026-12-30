'use client';

import React, { useEffect, useRef, useState } from 'react';

const LEFT_LABELS = [
  { id: 'harness', text: 'HARNESS', y1: 120, y2: 120, tx: 160, ty: 158 },
  { id: 'hooks', text: 'HOOKS', y1: 165, y2: 165, tx: 185, ty: 192 },
  { id: 'skills', text: 'SKILLS', y1: 210, y2: 210, tx: 175, ty: 224 },
  { id: 'loops', text: 'LOOP GUARD', y1: 255, y2: 255, tx: 205, ty: 248 },
  { id: 'triggers', text: 'WEBHOOKS', y1: 300, y2: 300, tx: 235, ty: 274 },
];

const RIGHT_LABELS = [
  { id: 'rag', text: 'HYBRID RAG', y1: 120, y2: 120, tx: 540, ty: 158 },
  { id: 'mcp', text: 'MCP 2.0', y1: 165, y2: 165, tx: 515, ty: 192 },
  { id: 'sandbox', text: 'AST SANDBOX', y1: 210, y2: 210, tx: 525, ty: 224 },
  { id: 'audit', text: 'SHA-256 CHAIN', y1: 255, y2: 255, tx: 495, ty: 248 },
  { id: 'embed', text: 'EMBEDROUTE', y1: 300, y2: 300, tx: 465, ty: 274 },
];

export default function CadToolboxSection() {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState(0);

  useEffect(() => {
    let raf = 0;
    const onScroll = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const el = wrapRef.current;
        if (!el) return;
        const rect = el.getBoundingClientRect();
        const total = rect.height - window.innerHeight;
        if (total <= 0) return;
        const p = Math.min(1, Math.max(0, -rect.top / total));
        setProgress(p);
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);

  const lineOffset = Math.max(0, 1000 - progress * 1450);
  const playheadMs = Math.round(progress * 1059);
  const tilt = -12 + progress * 24;

  return (
    <section
      ref={wrapRef}
      id="toolbox"
      className="relative h-[220vh] bg-[#ECEEF1] text-[#1E1F22] border-y border-black/10"
    >
      <div className="sticky top-0 h-[100dvh] flex flex-col justify-center px-5 md:px-12 overflow-hidden">
        <div className="max-w-[1360px] w-full mx-auto">
          <div className="text-center mb-5 md:mb-7">
            <span className="inline-flex items-center gap-2 font-mono text-[11px] font-semibold tracking-[0.12em] uppercase text-[#5865F2] mb-2">
              <span className="w-1.5 h-1.5 rounded-full bg-[#5865F2]" />
              Visual Builder + Harness Studio
            </span>
            <h2 className="text-[2rem] sm:text-[2.75rem] md:text-[3.5rem] font-extrabold tracking-[-0.03em] leading-[0.98] text-[#1E1F22]">
              The complete agent toolbox.
            </h2>
          </div>

          {/* Mock Studio CAD Window inspired by animejs.com #toolbox */}
          <div className="rounded-xl border border-black/15 bg-white shadow-[0_24px_70px_rgba(30,31,34,0.14)] overflow-hidden">
            {/* macOS Chrome */}
            <div className="flex items-center justify-between gap-4 px-4 py-2.5 bg-[#E3E5E8] border-b border-black/10">
              <div className="flex items-center gap-1.5">
                <span className="w-2.5 h-2.5 rounded-full bg-[#DA373C]" />
                <span className="w-2.5 h-2.5 rounded-full bg-[#F0B232]" />
                <span className="w-2.5 h-2.5 rounded-full bg-[#23A55A]" />
              </div>
              <div className="font-mono text-[11px] px-3 py-0.5 rounded bg-white/80 border border-black/10 text-[#4E5058]">
                localhost:4200/agents/create
              </div>
              <div className="font-mono text-[11px] font-semibold text-[#5865F2] tabular-nums">
                {playheadMs.toString().padStart(4, '0')} ms
              </div>
            </div>

            {/* CAD Body: Tree | Wireframe Engine w/ Leader Lines | Inspector */}
            <div className="grid grid-cols-1 lg:grid-cols-[190px_minmax(0,1fr)_210px] min-h-[360px] md:min-h-[410px]">
              {/* Left Tree */}
              <div className="hidden lg:flex flex-col border-r border-black/10 bg-[#F2F3F5] p-3.5 font-mono text-[11px] gap-1.5">
                <div className="text-[10px] font-bold tracking-[0.08em] text-[#5C5F66] uppercase mb-1">Graph Nodes</div>
                {['Trigger Input', 'before_model Hook', 'Progressive Skills', 'Hybrid RAG (HNSW)', 'Qwen2.5 / Ollama', 'MCP Tool Call', 'Loop Guard', 'SHA-256 Audit'].map((n, i) => {
                  const lit = progress > i * 0.1;
                  return (
                    <div
                      key={n}
                      className="flex items-center gap-2 px-2 py-1 rounded transition-colors"
                      style={{
                        background: lit ? 'rgba(88,101,242,0.12)' : 'transparent',
                        color: lit ? '#1E1F22' : '#6D6F78',
                      }}
                    >
                      <span
                        className="w-1.5 h-1.5 rounded-full flex-shrink-0"
                        style={{ background: lit ? '#5865F2' : '#B5BAC1' }}
                      />
                      <span className="truncate">{n}</span>
                    </div>
                  );
                })}
              </div>

              {/* Center Wireframe CAD Stage */}
              <div
                className="relative flex items-center justify-center p-2 md:p-4 overflow-hidden"
                style={{
                  backgroundImage: 'radial-gradient(rgba(30,31,34,0.12) 1px, transparent 1px)',
                  backgroundSize: '18px 18px',
                }}
              >
                <svg viewBox="0 0 700 400" className="w-full h-auto max-h-[390px]">
                  {/* Central Tilted Wireframe Cylindrical Engine */}
                  <g transform={`rotate(${tilt} 350 205)`}>
                    <ellipse cx="350" cy="205" rx="92" ry="92" fill="#FFFFFF" stroke="#1E1F22" strokeWidth="1.8" />
                    <ellipse cx="350" cy="205" rx="74" ry="74" fill="none" stroke="#5865F2" strokeWidth="1.4" strokeDasharray="6 4" />
                    <ellipse cx="350" cy="205" rx="52" ry="52" fill="#F2F3F5" stroke="#1E1F22" strokeWidth="1.2" />
                    <ellipse cx="350" cy="205" rx="18" ry="18" fill="#5865F2" opacity="0.9" />
                    {/* Wireframe ribs */}
                    {[0, 30, 60, 90, 120, 150].map((a) => (
                      <ellipse
                        key={a}
                        cx="350"
                        cy="205"
                        rx="92"
                        ry="30"
                        fill="none"
                        stroke="#1E1F22"
                        strokeOpacity="0.16"
                        strokeWidth="1"
                        transform={`rotate(${a} 350 205)`}
                      />
                    ))}
                  </g>

                  {/* Left SVG Leader Polylines */}
                  {LEFT_LABELS.map((item) => (
                    <g key={item.id}>
                      <path
                        d={`M 142 ${item.y1} L ${item.tx} ${item.y2} L 266 ${item.ty}`}
                        fill="none"
                        stroke="#5865F2"
                        strokeWidth="1.4"
                        pathLength="1000"
                        strokeDasharray="1000"
                        strokeDashoffset={lineOffset}
                      />
                      <circle cx="266" cy={item.ty} r="3" fill="#5865F2" opacity={progress > 0.2 ? 1 : 0} />
                      <text
                        x="134"
                        y={item.y1 + 4}
                        textAnchor="end"
                        fill="#1E1F22"
                        fontSize="11"
                        fontFamily="var(--font-mono)"
                        fontWeight="700"
                        letterSpacing="0.06em"
                      >
                        {item.text}
                      </text>
                    </g>
                  ))}

                  {/* Right SVG Leader Polylines */}
                  {RIGHT_LABELS.map((item) => (
                    <g key={item.id}>
                      <path
                        d={`M 558 ${item.y1} L ${item.tx} ${item.y2} L 434 ${item.ty}`}
                        fill="none"
                        stroke="#23A55A"
                        strokeWidth="1.4"
                        pathLength="1000"
                        strokeDasharray="1000"
                        strokeDashoffset={lineOffset}
                      />
                      <circle cx="434" cy={item.ty} r="3" fill="#23A55A" opacity={progress > 0.2 ? 1 : 0} />
                      <text
                        x="566"
                        y={item.y1 + 4}
                        textAnchor="start"
                        fill="#1E1F22"
                        fontSize="11"
                        fontFamily="var(--font-mono)"
                        fontWeight="700"
                        letterSpacing="0.06em"
                      >
                        {item.text}
                      </text>
                    </g>
                  ))}
                </svg>
              </div>

              {/* Right Inspector */}
              <div className="hidden lg:flex flex-col border-l border-black/10 bg-[#F2F3F5] p-3.5 font-mono text-[11px] gap-3">
                <div className="text-[10px] font-bold tracking-[0.08em] text-[#5C5F66] uppercase">Loop Guard</div>
                {[
                  { k: 'mode', v: 'react' },
                  { k: 'max_steps', v: '8' },
                  { k: 'doom_loop', v: '2x block' },
                  { k: 'cancel_flag', v: 'redis ttl' },
                  { k: 'streaming', v: 'sse token' },
                ].map((row) => (
                  <div key={row.k} className="flex items-center justify-between border-b border-black/10 pb-1.5">
                    <span className="text-[#5C5F66]">{row.k}</span>
                    <span className="font-bold text-[#1E1F22]">{row.v}</span>
                  </div>
                ))}
                <div className="mt-auto rounded-md bg-[#5865F2] text-white px-2.5 py-2 text-center font-semibold">
                  LIVE NODE TRACE
                </div>
              </div>
            </div>

            {/* Bottom Scrubber Track */}
            <div className="bg-[#E3E5E8] border-t border-black/10 px-4 py-2.5">
              <div className="relative h-5 flex items-center gap-2">
                <div className="flex-1 h-2.5 rounded-full bg-black/10 overflow-hidden relative">
                  <div
                    className="h-full bg-[#5865F2] rounded-full"
                    style={{ width: `${Math.max(4, progress * 100)}%` }}
                  />
                </div>
                <span className="font-mono text-[10px] font-semibold text-[#4E5058] tabular-nums w-12 text-right">
                  {Math.round(progress * 100)}%
                </span>
              </div>
            </div>
          </div>

          <div className="flex items-center justify-center gap-3 mt-5">
            <a
              href="http://localhost:4200/agents/create"
              className="px-5 py-2.5 rounded-md bg-[#5865F2] hover:bg-[#4752C4] text-white font-mono text-xs font-semibold tracking-wider uppercase transition-colors"
            >
              Open Visual Builder →
            </a>
            <a
              href="#engine-stage"
              className="px-5 py-2.5 rounded-md border border-black/20 hover:bg-black/5 text-[#1E1F22] font-mono text-xs font-semibold tracking-wider uppercase transition-colors"
            >
              Inspect Engine ↓
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}
