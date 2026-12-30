import type { Metadata, Viewport } from 'next';
import { Inter, JetBrains_Mono } from 'next/font/google';
import './globals.css';

const inter = Inter({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700', '800'],
  variable: '--font-inter',
  display: 'swap',
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-mono',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'Mnemos AI — Local-First GPU Agent Platform',
  description:
    'Zero-CUDA, multi-tenant AI agent platform with visual graph builder, SHA-256 audit chains, progressive skills, lifecycle hooks, hybrid RAG, and MCP Registry integration.',
};

export const viewport: Viewport = {
  themeColor: '#18191C',
  colorScheme: 'dark',
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`dark ${inter.variable} ${jetbrainsMono.variable}`}>
      <body className="font-sans antialiased bg-[#18191C] text-[#F2F3F5]">{children}</body>
    </html>
  );
}
