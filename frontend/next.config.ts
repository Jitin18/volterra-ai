import type { NextConfig } from "next";

// Client-driven SPA-style app: data comes from the FastAPI backend at runtime,
// so Cache Components / partial prefetching are intentionally not enabled.
const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
