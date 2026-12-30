'use client';

import React, { useEffect, useRef, useState } from 'react';

const MODULES = [
  { name: 'EmbedRoute (wgpu)', kb: 'Zero CUDA', pct: 28, color: '#5865F2' },
  { name: 'pgvector HNSW + BM25', kb: '384-dim', pct: 20, color: '#23A55A' },
  { name: 'AST Tool Sandbox', kb: 'Isolated IPC', pct: 16, color: '#F0B232' },
  { name: 'Redis Cancel & PubSub', kb: '<1ms flag', pct: 12, color: '#5865F2' },
  { name: 'SHA-256 Audit Chain', kb: 'Tamper-proof', pct: 14, color: '#23A55A' },
  { name: 'Ollama q4_k Pull', kb: 'Local LLM', pct: 10, color: '#949BA4' },
];

export default function ModulesExplodedSection() {
  const wrapRef = useRef<HTMLDivElement>(null);
  const [p, setP] = useState(0);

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
        setP(Math.min(1, Math.max(0, -rect.top / total)));
      });
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();
    return () => {
      window.removeEventListener('scroll', onScroll);
      cancelAnimationFrame(raf);
    };
  }, []);

  // Exploded vertical separation factor (0 -> 1 -> 0.85)
  const sep = Math.min(1, p * 1.45);
  const targetVram = (2.0 - sep * 1.15).toFixed(2);
  const barScale = Math.max(0.42, 1 - sep * 0.56);

  return (
    <section
      ref={wrapRef}
      id="modules"
      className="relative h-[180vh] bg-[#ECEEF1] text-[#1E1F22] border-y border-black/10"
    >
      <div className="sticky top-0 h-[100dvh] flex items-center px-5 md:px-12 overflow-hidden">
        <div className="max-w-[1360px] w-full mx-auto grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_480px] gap-10 items-center">
          {/* Copy + Shrinking Footprint Readout */}
          <div className="space-y-6">
            <div>
              <span className="inline-flex items-center gap-2 font-mono text-[11px] font-semibold tracking-[0.12em] uppercase text-[#5865F2] mb-2">
                <span className="w-1.5 h-1.5 rounded-full bg-[#23A55A]" />
                Modular Zero-CUDA Stack
              </span>
              <h2 className="text-[2.2rem] sm:text-[3rem] md:text-[3.5rem] font-extrabold tracking-[-0.03em] leading-[0.98]">
                A lightweight and modular runtime.
              </h2>
              <p className="mt-4 text-base md:text-lg text-[#4E5058] max-w-[34rem]">
                Run full multi-tenant RAG, visual graph execution, MCP tools, and quantized open-source LLMs even on 2 GB laptop GPUs via WebGPU/Vulkan and Ollama.
              </p>
            </div>

            {/* Live Shrinking Segmented Bar (replicates animejs.com #modules KB calculator) */}
            <div className="p-5 rounded-xl bg-white border border-black/10 shadow-sm space-y-3 max-w-[34rem]">
              <div className="flex items-baseline justify-between font-mono">
                <span className="text-xs uppercase tracking-wider text-[#5C5F66]">Active VRAM Footprint</span>
                <span className="text-2xl font-extrabold text-[#1E1F22] tabular-nums">{targetVram} GB</span>
              </div>
              <div className="h-3.5 rounded-full bg-[#E3E5E8] overflow-hidden flex">
                {MODULES.map((m) => (
                  <div
                    key={m.name}
                    style={{
                      width: `${m.pct * barScale}%`,
                      backgroundColor: m.color,
                      transition: 'width 120ms linear',
                    }}
                  />
                ))}
              </div>
              <div className="grid grid-cols-2 gap-x-4 gap-y-2 pt-2">
                {MODULES.map((m) => (
                  <div key={m.name} className="flex items-center justify-between text-[11px] font-mono gap-2">
                    <span className="flex items-center gap-1.5 truncate text-[#1E1F22]">
                      <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ backgroundColor: m.color }} />
                      <span className="truncate">{m.name}</span>
                    </span>
                    <span className="text-[#5C5F66] flex-shrink-0">{m.kb}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Exploded 3D Stacked Architectural Rings */}
          <div className="relative h-[360px] md:h-[440px] flex items-center justify-center">
            {MODULES.map((m, idx) => {
              const baseOffset = (idx - 2.5) * 20;
              const exploded = (idx - 2.5) * (20 + sep * 42);
              return (
                <div
                  key={m.name}
                  className="absolute w-[280px] sm:w-[340px] h-[54px] rounded-xl border bg-white/95 shadow-md flex items-center justify-between px-4 font-mono text-xs"
                  style={{
                    borderColor: m.color,
                    transform: `translateY(${exploded}px) perspective(900px) rotateX(${52 - sep * 18}deg)`,
                    zIndex: MODULES.length - idx,
                    transition: 'transform 80ms linear',
                    marginTop: `${baseOffset * 0.15}px`,
                  }}
                >
                  <span className="font-bold text-[#1E1F22]">{m.name}</span>
                  <span
                    className="px-2 py-0.5 rounded text-[10px] font-bold text-white"
                    style={{ backgroundColor: m.color }}
                  >
                    {m.kb}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
