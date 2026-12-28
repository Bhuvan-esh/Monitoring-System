// The dashboard's colours and fonts. After using a new Tailwind class, build the styles again (needs internet once):
//   cd web && npx tailwindcss@3.4.17 -c vendor/tailwind.config.js -o vendor/tailwind.css --minify
module.exports = {
  content: ['./index.html', './js/**/*.js'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
      },
      colors: {
        canvas: '#F7F6F2',
        line: '#E8E6E1',
        ink: '#1C1B19',
        brand: { 50: '#EEF6F4', 100: '#D6EBE6', 500: '#1F8A70', 600: '#177560', 700: '#125E4D' },
      },
    },
  },
};
