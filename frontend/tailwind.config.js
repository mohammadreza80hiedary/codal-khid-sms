/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Vazirmatn Variable"', 'Vazirmatn', 'Tahoma', '"Segoe UI"', 'system-ui', 'sans-serif'],
      },
      colors: {
        brand: {
          50: '#eef6fb',
          100: '#d6e9f5',
          200: '#aed3ea',
          300: '#7ab6da',
          400: '#4393c3',
          500: '#2475a8',
          600: '#185d8c',
          700: '#144b71',
          800: '#0f3d5e',
          900: '#0b2c45',
        },
      },
    },
  },
  plugins: [],
}
