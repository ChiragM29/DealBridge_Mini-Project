// The DealBridge look: the deep green and amber of the slides, warm paper backgrounds, a serif for headings and Inter for text.
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        ink: { DEFAULT: "#16201C", soft: "#3E4B46", mute: "#6F7F7A" },
        pine: { 50: "#EEF3F1", 100: "#D6E3DE", 200: "#AFC8BF", 400: "#3E7A68", 600: "#165446", 700: "#0F3D33", 800: "#0B2F27", 900: "#08221C" },
        gold: { 50: "#FDF6EA", 100: "#F8E7C7", 300: "#EEC173", 400: "#E3A13B", 600: "#B97A1C" },
        paper: { DEFAULT: "#F7F5F0", deep: "#EFEBE2", line: "#E5DFD3" },
        go: "#1F8A5B", warn: "#C58A12", stop: "#C2412D",
      },
      fontFamily: { display: ["Fraunces", "Georgia", "serif"], sans: ["Inter", "system-ui", "sans-serif"] },
      boxShadow: { card: "0 1px 2px rgba(22,32,28,.05), 0 8px 24px -12px rgba(22,32,28,.18)", lift: "0 18px 40px -18px rgba(15,61,51,.45)" },
      keyframes: {
        shimmer: { "0%": { backgroundPosition: "-400px 0" }, "100%": { backgroundPosition: "400px 0" } },
        floaty: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-6px)" } },
      },
      animation: { shimmer: "shimmer 1.4s linear infinite", floaty: "floaty 5s ease-in-out infinite" },
    },
  },
  plugins: [],
};
