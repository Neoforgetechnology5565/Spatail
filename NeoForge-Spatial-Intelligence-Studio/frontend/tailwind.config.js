/** NeoForge design tokens: deep charcoal surfaces with blue / cyan accents. */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        bg: '#0a0d12', surface: '#10141b', panel: '#141922', raised: '#1a2030', line: '#242c3a', 'line-soft': '#1b2230',
        ink: '#e7edf6', mute: '#8794a8', faint: '#5c687b',
        brand: { 300: '#7cb4ff', 400: '#4f95ff', 500: '#2f7cf6', 600: '#2563eb', 700: '#1d4ed8' },
        cyan: { 300: '#67e8f9', 400: '#22d3ee', 500: '#06b6d4' },
        ok: '#34d399', warn: '#fbbf24', bad: '#f87171',
      },
      fontFamily: {
        sans: ['Inter', 'Segoe UI', 'system-ui', '-apple-system', 'Roboto', 'Ubuntu', 'Helvetica Neue', 'Arial', 'sans-serif'],
        mono: ['JetBrains Mono', 'SFMono-Regular', 'Ubuntu Mono', 'Consolas', 'monospace'],
      },
      boxShadow: { card: '0 1px 0 0 rgba(255,255,255,0.03) inset, 0 8px 24px -12px rgba(0,0,0,0.6)' },
      keyframes: { fadeIn: { from: { opacity: 0, transform: 'translateY(4px)' }, to: { opacity: 1, transform: 'none' } } },
      animation: { fade: 'fadeIn .25s ease-out' },
    },
  },
  plugins: [],
}
