import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./src/**/*.{js,ts,jsx,tsx,mdx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        obsidian: '#1E1F22',
        slatebase: '#2B2D31',
        panel: '#313338',
        elevated: '#383A40',
        blurple: '#5865F2',
        blurpleHover: '#4752C4',
        emerald: '#23A55A',
        amber: '#F0B232',
        crimson: '#DA373C',
      },
      fontFamily: {
        sans: ['var(--font-inter)', 'system-ui', 'sans-serif'],
        mono: ['var(--font-mono)', 'ui-monospace', 'monospace'],
      },
    },
  },
  plugins: [],
};

export default config;
