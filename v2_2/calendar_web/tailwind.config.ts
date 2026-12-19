import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        primary: "#1A73E8",
        "primary-hover": "#1557B0",
        "google-gray": "#F1F3F4",
        "google-border": "#DADCE0",
        "text-primary": "#3C4043",
        "text-secondary": "#70757A",
      },
      gridTemplateRows: {
        "48": "repeat(48, minmax(0, 1fr))",
      },
      fontFamily: {
        display: ["system-ui", "sans-serif"],
      },
    },
  },
  plugins: [],
};

export default config;
