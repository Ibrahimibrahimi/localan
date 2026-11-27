/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./lanshare/templates/**/*.html", "./lanshare/static/**/*.js"],
  theme: { extend: {} },
  plugins: [require("daisyui")],
  daisyui: {
    themes: [
      {
        lanshare: {
          "primary": "#2f5bea", "primary-content": "#ffffff",
          "secondary": "#0e9f8e", "accent": "#f59e0b",
          "neutral": "#1f2937", "base-100": "#ffffff", "base-200": "#f3f6fb",
          "base-300": "#e3e9f3", "info": "#3b82f6", "success": "#16a34a",
          "warning": "#f59e0b", "error": "#e11d48"
        }
      }
    ]
  }
};
