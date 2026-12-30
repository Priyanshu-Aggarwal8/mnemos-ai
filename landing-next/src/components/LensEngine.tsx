'use client';

import React, { useMemo } from 'react';

interface LensEngineProps {
  /** Normalized scroll progress inside the optical stage (0..1) */
  stageProgress: number;
  /** Active feature chapter index (0..5) */
  chapterIndex: number;
  /** Local progress inside the active chapter (0..1) */
  localProgress: number;
}

const CHAPTER_ACCENTS = [
  '#5865F2', // 01 Harness & Audit Chain
  '#23A55A', // 02 Hybrid RAG
  '#5865F2', // 03 Graph Compiler
  '#F0B232', // 04 Skills & Hooks
  '#23A55A', // 05 MCP & Sandbox
  '#5865F2', // 06 Zero-CUDA Runtime
];

export default function LensEngine({ stageProgress, chapterIndex, localProgress }: LensEngineProps) {
  const accent = CHAPTER_ACCENTS[chapterIndex] || '#5865F2';

  // 60 radial bezel ticks
  const ticks = useMemo(() => Array.from({ length: 60 }, (_, i) => i), []);
  // 13x13 radial dot matrix for Chapter 02 (Hybrid RAG)
  const dotGrid = useMemo(() => {
    const items: { r: number; c: number; dist: number }[] = [];
    for (let r = 0; r < 13; r++) {
      for (let c = 0; c < 13; c++) {
        const dist = Math.hypot(r - 6, c - 6);
        items.push({ r, c, dist });
      }
    }
    return items;
  }, []);
  // Concentric contour rings for Chapter 03 (Graph Compiler)
  const rings = useMemo(() => Array.from({ length: 9 }, (_, i) => i), []);
  // Monospace scramble grid for Chapter 04 (Skills & Hooks)
  const glyphRows = useMemo(
    () => [
      'BEFORE_AGENT_HOOK··',
      'REDACT_PII_MASK:OK·',
      'SKILLS.MATCH(Q)····',
      '··[SEC_OPS_POLICY]·',
      '··[SQL_ANALYST_MD]·',
      'INJECT_SYSTEM_CTX··',
      'LOOP_GUARD:REACT···',
      'MAX_STEPS=08/DOOM=2',
      'SHA256::GENESIS→0F9',
    ],
    []
  );

  // Outer active ring segment arc rotation matching animejs.com bezel sweep
  const arcOffset = chapterIndex * 60 + localProgress * 18;
  const chronoAngle = stageProgress * 1080;
  const orbitAngle = stageProgress * 720;

  return (
    <div className="relative flex items-center justify-center w-[300px] h-[300px] sm:w-[390px] sm:h-[390px] md:w-[440px] md:h-[440px] select-none">
      {/* Deep cylindrical shadow halo */}
      <div
        className="absolute inset-[-14%] rounded-full pointer-events-none transition-colors duration-500"
        style={{
          background: `radial-gradient(circle, ${accent}22 0%, rgba(24,25,28,0) 68%)`,
        }}
      />

      {/* Outer machined dark bezel ring */}
      <svg
        viewBox="0 0 440 440"
        className="absolute inset-0 w-full h-full pointer-events-none"
        aria-hidden="true"
      >
        <defs>
          <radialGradient id="lensGlass" cx="50%" cy="42%" r="58%">
            <stop offset="0%" stopColor="#2B2D31" />
            <stop offset="72%" stopColor="#1E1F22" />
            <stop offset="100%" stopColor="#141517" />
          </radialGradient>
        </defs>

        {/* Outer metallic housing */}
        <circle cx="220" cy="220" r="214" fill="#1B1C1F" stroke="rgba(255,255,255,0.12)" strokeWidth="1.5" />
        <circle cx="220" cy="220" r="200" fill="none" stroke="rgba(255,255,255,0.06)" strokeWidth="8" />

        {/* 6-segment bezel arc — active chapter glows in semantic accent */}
        {[0, 1, 2, 3, 4, 5].map((seg) => {
          const isActive = seg === chapterIndex;
          const circumference = 2 * Math.PI * 200;
          const segLen = circumference / 6 - 10;
          const rot = seg * 60 - 90;
          return (
            <circle
              key={seg}
              cx="220"
              cy="220"
              r="200"
              fill="none"
              stroke={isActive ? accent : 'rgba(255,255,255,0.10)'}
              strokeWidth={isActive ? 5 : 2.5}
              strokeLinecap="round"
              strokeDasharray={`${segLen} ${circumference}`}
              transform={`rotate(${rot} 220 220)`}
              style={{
                transition: 'stroke 320ms ease, stroke-width 320ms ease, opacity 320ms ease',
                opacity: isActive ? 1 : 0.65,
              }}
            />
          );
        })}

        {/* Inner lens glass well */}
        <circle cx="220" cy="220" r="184" fill="url(#lensGlass)" stroke="rgba(255,255,255,0.09)" strokeWidth="1" />

        {/* Rotating radial tick dial */}
        <g transform={`rotate(${arcOffset * 0.25} 220 220)`}>
          {ticks.map((i) => {
            const major = i % 5 === 0;
            const angle = (i * 6 * Math.PI) / 180;
            const r1 = major ? 168 : 173;
            const r2 = 180;
            const x1 = 220 + Math.cos(angle) * r1;
            const y1 = 220 + Math.sin(angle) * r1;
            const x2 = 220 + Math.cos(angle) * r2;
            const y2 = 220 + Math.sin(angle) * r2;
            return (
              <line
                key={i}
                x1={x1}
                y1={y1}
                x2={x2}
                y2={y2}
                stroke={major ? accent : 'rgba(255,255,255,0.22)'}
                strokeWidth={major ? 2 : 1}
                opacity={major ? 0.9 : 0.5}
              />
            );
          })}
        </g>

        {/* Glass sheen arc */}
        <path
          d="M 96 140 A 150 150 0 0 1 344 140"
          fill="none"
          stroke="rgba(255,255,255,0.07)"
          strokeWidth="2"
          strokeLinecap="round"
        />
      </svg>

      {/* Inner 400x400 Optical Viewport (mirrors Anime.js CSS3DRenderer `.output`) */}
      <div className="relative w-[68%] h-[68%] rounded-full overflow-hidden flex items-center justify-center">
        {/* 01 · Harness Chronograph & Hash Chain */}
        {chapterIndex === 0 && (
          <svg viewBox="0 0 260 260" className="w-full h-full">
            <circle cx="130" cy="130" r="108" fill="none" stroke="rgba(255,255,255,0.08)" strokeDasharray="3 5" />
            {/* 3 sub-dials */}
            {[
              { cx: 88, cy: 142, label: 'HOOK', speed: 1.4 },
              { cx: 172, cy: 142, label: 'TOOL', speed: -1.8 },
              { cx: 130, cy: 84, label: 'LOOP', speed: 2.2 },
            ].map((d) => (
              <g key={d.label}>
                <circle cx={d.cx} cy={d.cy} r="28" fill="#1E1F22" stroke="rgba(88,101,242,0.45)" strokeWidth="1.2" />
                <line
                  x1={d.cx}
                  y1={d.cy}
                  x2={d.cx}
                  y2={d.cy - 20}
                  stroke="#5865F2"
                  strokeWidth="2"
                  strokeLinecap="round"
                  transform={`rotate(${chronoAngle * d.speed} ${d.cx} ${d.cy})`}
                />
                <circle cx={d.cx} cy={d.cy} r="2.5" fill="#F2F3F5" />
                <text
                  x={d.cx}
                  y={d.cy + 16}
                  textAnchor="middle"
                  fill="#949BA4"
                  fontSize="7"
                  fontFamily="var(--font-mono)"
                  letterSpacing="0.08em"
                >
                  {d.label}
                </text>
              </g>
            ))}
            {/* Sweep main hand */}
            <line
              x1="130"
              y1="130"
              x2="130"
              y2="34"
              stroke="#F2F3F5"
              strokeWidth="2"
              strokeLinecap="round"
              transform={`rotate(${chronoAngle * 0.45} 130 130)`}
            />
            <circle cx="130" cy="130" r="5" fill="#5865F2" stroke="#F2F3F5" strokeWidth="1.5" />
            <text
              x="130"
              y="206"
              textAnchor="middle"
              fill="#B5BAC1"
              fontSize="9"
              fontFamily="var(--font-mono)"
              letterSpacing="0.1em"
            >
              SHA-256 CHAIN OK
            </text>
          </svg>
        )}

        {/* 02 · Hybrid RAG 13×13 Radial Dot Matrix */}
        {chapterIndex === 1 && (
          <svg viewBox="0 0 260 260" className="w-full h-full">
            {dotGrid.map(({ r, c, dist }) => {
              const wave = Math.sin(dist * 0.85 - localProgress * Math.PI * 4);
              const radius = 2.6 + (wave * 0.5 + 0.5) * 3.8;
              const op = Math.max(0.18, 1 - dist / 9.2);
              const active = wave > 0.35;
              return (
                <circle
                  key={`${r}-${c}`}
                  cx={28 + c * 17}
                  cy={28 + r * 17}
                  r={radius}
                  fill={active ? '#23A55A' : '#5865F2'}
                  opacity={op}
                />
              );
            })}
          </svg>
        )}

        {/* 03 · Graph Compiler Concentric Drawable Contours */}
        {chapterIndex === 2 && (
          <svg viewBox="0 0 260 260" className="w-full h-full">
            {rings.map((i) => {
              const r = 20 + i * 12;
              const circ = 2 * Math.PI * r;
              const drawFrac = Math.min(1, Math.max(0.15, Math.sin((localProgress + i * 0.08) * Math.PI)));
              const rot = (i % 2 === 0 ? 1 : -1) * stageProgress * 220 + i * 18;
              return (
                <circle
                  key={i}
                  cx="130"
                  cy="130"
                  r={r}
                  fill="none"
                  stroke={i % 3 === 0 ? '#5865F2' : '#B5BAC1'}
                  strokeWidth={i % 3 === 0 ? 2 : 1.1}
                  strokeDasharray={`${circ * drawFrac} ${circ}`}
                  strokeLinecap="round"
                  opacity={0.35 + (1 - i / rings.length) * 0.6}
                  transform={`rotate(${rot} 130 130)`}
                />
              );
            })}
            <circle cx="130" cy="130" r="8" fill="#5865F2" />
            <text
              x="130"
              y="238"
              textAnchor="middle"
              fill="#949BA4"
              fontSize="8.5"
              fontFamily="var(--font-mono)"
            >
              TOPO_BFS COMPILED
            </text>
          </svg>
        )}

        {/* 04 · Progressive Skills & Hooks Scrambling Matrix */}
        {chapterIndex === 3 && (
          <div className="font-mono text-[10px] sm:text-[11px] leading-[1.7] tracking-[0.14em] text-center px-3">
            {glyphRows.map((row, idx) => {
              const shift = Math.round((localProgress * 6 + idx * 0.9) % 4);
              const highlight = idx === Math.floor(localProgress * glyphRows.length) % glyphRows.length;
              return (
                <div
                  key={row}
                  style={{
                    transform: `translateX(${(shift - 1.5) * 4}px)`,
                    color: highlight ? '#F0B232' : idx % 2 === 0 ? '#F2F3F5' : '#949BA4',
                    opacity: highlight ? 1 : 0.72,
                    transition: 'transform 140ms linear, color 200ms ease',
                  }}
                >
                  {row}
                </div>
              );
            })}
          </div>
        )}

        {/* 05 · MCP Registry HUD Crosshair & Orbiting Probes */}
        {chapterIndex === 4 && (
          <svg viewBox="0 0 260 260" className="w-full h-full">
            <circle cx="130" cy="130" r="96" fill="none" stroke="rgba(255,255,255,0.12)" strokeDasharray="4 6" />
            <ellipse
              cx="130"
              cy="130"
              rx="102"
              ry="46"
              fill="none"
              stroke="#23A55A"
              strokeWidth="1.4"
              opacity="0.7"
              transform={`rotate(${-24 + localProgress * 18} 130 130)`}
            />
            <ellipse
              cx="130"
              cy="130"
              rx="102"
              ry="46"
              fill="none"
              stroke="#5865F2"
              strokeWidth="1.2"
              opacity="0.6"
              transform={`rotate(${36 - localProgress * 18} 130 130)`}
            />
            {/* Crosshair reticle */}
            <line x1="130" y1="26" x2="130" y2="234" stroke="rgba(255,255,255,0.14)" strokeWidth="1" />
            <line x1="26" y1="130" x2="234" y2="130" stroke="rgba(255,255,255,0.14)" strokeWidth="1" />
            {/* Orbiting MCP tool probes */}
            {[0, 120, 240].map((deg, idx) => {
              const rad = ((orbitAngle + deg) * Math.PI) / 180;
              const px = 130 + Math.cos(rad) * 86;
              const py = 130 + Math.sin(rad) * 86;
              return (
                <g key={deg}>
                  <circle cx={px} cy={py} r="7" fill={idx === 0 ? '#23A55A' : '#5865F2'} />
                  <circle cx={px} cy={py} r="13" fill="none" stroke={idx === 0 ? '#23A55A' : '#5865F2'} opacity="0.45" />
                </g>
              );
            })}
            <rect x="108" y="114" width="44" height="32" rx="6" fill="#2B2D31" stroke="#23A55A" strokeWidth="1.5" />
            <text x="130" y="133" textAnchor="middle" fill="#F2F3F5" fontSize="9.5" fontFamily="var(--font-mono)" fontWeight="700">
              MCP
            </text>
          </svg>
        )}

        {/* 06 · Zero-CUDA GPU Primitive Cluster */}
        {chapterIndex === 5 && (
          <svg viewBox="0 0 260 260" className="w-full h-full">
            {[
              { x: 130, y: 130, s: 44, r: orbitAngle * 0.35, c: '#5865F2' },
              { x: 84, y: 92, s: 24, r: -orbitAngle * 0.5, c: '#23A55A' },
              { x: 176, y: 92, s: 24, r: orbitAngle * 0.45, c: '#B5BAC1' },
              { x: 84, y: 168, s: 24, r: orbitAngle * 0.6, c: '#F0B232' },
              { x: 176, y: 168, s: 24, r: -orbitAngle * 0.4, c: '#5865F2' },
            ].map((b, i) => {
              const spread = Math.sin(localProgress * Math.PI) * 10;
              const ox = b.x < 130 ? -spread : b.x > 130 ? spread : 0;
              const oy = b.y < 130 ? -spread : b.y > 130 ? spread : 0;
              return (
                <rect
                  key={i}
                  x={b.x + ox - b.s / 2}
                  y={b.y + oy - b.s / 2}
                  width={b.s}
                  height={b.s}
                  rx="6"
                  fill="none"
                  stroke={b.c}
                  strokeWidth={i === 0 ? 2.2 : 1.5}
                  transform={`rotate(${b.r} ${b.x + ox} ${b.y + oy})`}
                />
              );
            })}
            <text x="130" y="232" textAnchor="middle" fill="#B5BAC1" fontSize="8.5" fontFamily="var(--font-mono)" letterSpacing="0.12em">
              ZERO-CUDA · WGPU
            </text>
          </svg>
        )}
      </div>
    </div>
  );
}
