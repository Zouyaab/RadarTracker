/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: { 950: "#040a14", 900: "#071122", 850: "#0a1729", 800: "#0d1d33", 700: "#14294a", 600: "#1d3863" },
        phosphor: { DEFAULT: "#3df58f", dim: "#1f9e5c", faint: "#0f4d2e" },
        coop: "#2fd4ff",
        dark: "#ff4fd8",
        caution: "#ffb020",
        warning: "#ff3b5c",
        advisory: "#7aa7ff",
        clutter: "#7c8aa3",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      keyframes: {
        flash: { "0%,100%": { backgroundColor: "rgba(255,59,92,0.10)" }, "50%": { backgroundColor: "rgba(255,59,92,0.35)" } },
        pulseDot: { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.35" } },
      },
      animation: { flash: "flash 0.9s ease-in-out 3", pulseDot: "pulseDot 1.6s ease-in-out infinite" },
    },
  },
  plugins: [],
};
