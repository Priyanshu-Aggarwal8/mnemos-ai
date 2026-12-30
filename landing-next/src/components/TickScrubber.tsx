'use client';

import React, { useMemo } from 'react';

interface TickScrubberProps {
  chapterIndex: number;
  chapterTitle: string;
  codeSnippet: string;
  stageProgress: number;
  totalChapters: number;
  onJump: (idx: number) => void;
}

export default function TickScrubber({
  chapterIndex,
  chapterTitle,
  codeSnippet,
  stageProgress,
  totalChapters,
  onJump,
}: TickScrubberProps) {
  const ticks = useMemo(() => Array.from({ length: 48 }, (_, i) => i), []);

  return (
    <div className="w-full md:w-[310px] rounded-xl border border-white/10 bg-[#1E1F22]/90 backdrop-blur-md p-3.5 shadow-[0_14px_40px_rgba(0,0,0,0.45)]">
      {/* Contextual Code / Telemetry Card */}
      <div className="flex items-center justify-between text-[10px] font-mono uppercase tracking-[0.1em] text-[#949BA4] mb-1.5">
        <span>0{chapterIndex + 1} · {chapterTitle}</span>
        <span className="text-[#5865F2] tabular-nums">{Math.round(stageProgress * 100)}%</span>
      </div>
      <pre className="text-[11px] font-mono leading-relaxed text-[#F2F3F5] bg-[#18191C] rounded-lg px-3 py-2 border border-white/5 overflow-x-auto mb-3">
        <code>{codeSnippet}</code>
      </pre>

      {/* Horizontal Tick-Mark Ruler Scrubber */}
      <div className="relative h-5 flex items-center justify-between" aria-label="Chapter scroll progress">
        {ticks.map((t) => {
          const major = t % 8 === 0;
          const active = t / (ticks.length - 1) <= stageProgress;
          return (
            <span
              key={t}
              className="w-[1px] transition-colors"
              style={{
                height: major ? '14px' : '7px',
                backgroundColor: active ? '#5865F2' : 'rgba(255,255,255,0.18)',
              }}
            />
          );
        })}
        {/* Glowing Blurple playhead cursor */}
        <span
          className="absolute top-0 bottom-0 w-[3px] rounded-full bg-[#5865F2] shadow-[0_0_10px_#5865F2]"
          style={{ left: `calc(${Math.min(99, Math.max(0, stageProgress * 100))}% - 1.5px)` }}
        />
      </div>

      {/* Chapter jump buttons */}
      <div className="grid grid-cols-6 gap-1 mt-2">
        {Array.from({ length: totalChapters }, (_, i) => (
          <button
            key={i}
            type="button"
            aria-label={`Jump to chapter 0${i + 1}`}
            onClick={() => onJump(i)}
            className="h-5 rounded font-mono text-[10px]"
            style={{
              backgroundColor: i === chapterIndex ? '#5865F2' : 'rgba(255,255,255,0.05)',
              color: i === chapterIndex ? '#FFFFFF' : '#949BA4',
            }}
          >
            {`0${i + 1}`}
          </button>
        ))}
      </div>
    </div>
  );
}
