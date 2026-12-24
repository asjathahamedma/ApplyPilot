/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#152536",
        muted: "#718096",
        accent: "#3569e8",
      },
      boxShadow: {
        card: "0 2px 10px rgba(21, 37, 54, 0.035)",
      },
    },
  },
  plugins: [],
};
