const plugin = require('tailwindcss/plugin');
const presentation = require('../packages/presentation/tokens.json');

// Offsets come from the shared presentation tokens; the colour is a CSS variable
// so one class per tier covers both themes and still accepts `shadow-<color>` tints.
const brutalShadow = (offset, color = 'var(--brutal-shadow-color)') =>
  `${offset}px ${offset}px 0 0 ${color}`;
/**** @type {import('tailwindcss').Config} ****/
module.exports = {
  darkMode: 'class',
  content: [
    './index.html',
    './src/**/*.{ts,tsx,js,jsx}'
  ],
  theme: {
    extend: {
      borderWidth: { 2: `${presentation.borderWidth}px` },
      colors: {
        // Neo-Brutalist Tech-Forward Palette
        brand: {
          50: '#f8fafc',
          100: '#f1f5f9',
          200: '#e2e8f0',
          300: '#cbd5e1',
          400: '#94a3b8',
          500: '#64748b',
          600: '#475569',
          700: '#334155',
          800: '#1e293b',
          900: '#0f172a',
        },
        // Neo-Brutalist core colors
        brutal: {
          ...presentation.colors,
          yellow: 'var(--brutal-yellow)',
          red: 'var(--suzent-red)',
        },
        primary: {
          50: '#f0f9ff',
          100: '#e0f2fe',
          200: '#bae6fd',
          300: '#7dd3fc',
          400: '#38bdf8',
          500: '#0ea5e9',
          600: '#0284c7',
          700: '#0369a1',
        }
      },
      boxShadow: {
        'brutal-sm': brutalShadow(presentation.shadowOffset),
        'brutal-overlay': brutalShadow(presentation.shadowOffsetOverlay),
        'brutal': brutalShadow(presentation.shadowOffsetHeavy),
        'brutal-lg': brutalShadow(6),
        'brutal-xl': brutalShadow(8),
        'brutal-blue': brutalShadow(presentation.shadowOffsetHeavy, presentation.colors.blue),
        'brutal-green': brutalShadow(presentation.shadowOffsetHeavy, presentation.colors.green),
      },
      borderWidth: {
        '3': '3px',
      },
      keyframes: {
        shimmer: {
          '0%': { backgroundPosition: '200% 0' },
          '100%': { backgroundPosition: '-200% 0' }
        },
        slideIn: {
          '0%': { opacity: '0', transform: 'translateY(-8px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' }
        },
        fadeIn: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' }
        },
        scaleIn: {
          '0%': { opacity: '0', transform: 'scale(0.95)' },
          '100%': { opacity: '1', transform: 'scale(1)' }
        },
        pulse: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.6' }
        },
        // Neo-brutalist animations - quick, harsh, mechanical
        brutalPop: {
          '0%': { transform: 'scale(0.95)' },
          '100%': { transform: 'scale(1)' }
        },
        brutalBlink: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0' }
        },
        brutalSlide: {
          '0%': { transform: 'translateX(-4px)', opacity: '0' },
          '100%': { transform: 'translateX(0)', opacity: '1' }
        },
        brutalDrop: {
          '0%': { transform: 'translateY(-8px)', opacity: '0' },
          '100%': { transform: 'translateY(0)', opacity: '1' }
        },
        viewFade: {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' }
        },
        brutalGlitch: {
          '0%, 100%': { transform: 'translate(0, 0)' },
          '33%': { transform: 'translate(-2px, 0)' },
          '66%': { transform: 'translate(2px, 0)' }
        },
        brutalShake: {
          '0%, 100%': { transform: 'translateX(0)' },
          '25%': { transform: 'translateX(-2px)' },
          '75%': { transform: 'translateX(2px)' }
        },
        brutalSpinOuter: {
          '0%': { transform: 'rotate(0deg)' },
          '100%': { transform: 'rotate(360deg)' }
        },
        brutalSpinInner: {
          '0%': { transform: 'rotate(0deg)' },
          '100%': { transform: 'rotate(-360deg)' }
        },
        brutalProgressSegment: {
          '0%, 100%': {
            backgroundColor: '#FFFFFF',
            borderColor: '#000000'
          },
          '25%': {
            backgroundColor: '#0066FF',
            borderColor: '#FFFFFF'
          },
          '50%': {
            backgroundColor: '#FFE666',
            borderColor: '#000000'
          },
          '75%': {
            backgroundColor: '#A8E6A3',
            borderColor: '#FFFFFF'
          }
        },
        brutalBounce: {
          '0%, 100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(-4px)' }
        },
        brutalSlideBar: {
          '0%': { left: '-33%' },
          '100%': { left: '100%' }
        }
      },
      animation: {
        shimmer: 'shimmer 3s linear infinite',
        slideIn: 'slideIn 0.3s ease-out',
        fadeIn: 'fadeIn 0.4s ease-out',
        scaleIn: 'scaleIn 0.3s ease-out',
        pulse: 'pulse 2s ease-in-out infinite',
        'brutal-pop': 'brutalPop 0.15s linear',
        'brutal-blink': 'brutalBlink 1s step-end infinite',
        'brutal-slide': 'brutalSlide 0.2s linear',
        'brutal-drop': 'brutalDrop 0.15s linear',
        'brutal-glitch': 'brutalGlitch 0.3s linear infinite',
        'brutal-shake': 'brutalShake 0.2s linear',
        'brutal-spin-outer': 'brutalSpinOuter 3s linear infinite',
        'brutal-spin-inner': 'brutalSpinInner 2s linear infinite',
        'brutal-progress': 'brutalProgressSegment 2s linear infinite',
        'view-fade': 'viewFade 0.3s ease-out'
      },
      fontFamily: {
        'sans': [
          'var(--suzent-font-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif)'
        ],
        'serif': [
          'Georgia',
          '"Songti SC"',
          '"SimSun"',
          '"Source Han Serif SC"',
          '"Noto Serif CJK SC"',
          '"Times New Roman"',
          'serif'
        ],
        'mono': [
          'Consolas',
          'JetBrains Mono',
          'Fira Code',
          'SFMono-Regular',
          'Menlo',
          'Monaco',
          'Liberation Mono',
          'Ubuntu Mono',
          'DejaVu Sans Mono',
          'Segoe UI Symbol',
          'Courier New',
          'monospace'
        ],
        'brutal': ['Arial Black', 'Arial', 'sans-serif'],
      }
    }
  },
  plugins: [
    require('@tailwindcss/typography'),
    plugin(({ addBase }) => {
      addBase({
        ':root': { '--brutal-shadow-color': presentation.colors.black },
        '.dark': { '--brutal-shadow-color': presentation.colors['shadow-dark'] },
      });
    }),
  ]
};
