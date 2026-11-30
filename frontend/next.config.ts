import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  /* config options here */
  cacheComponents: true,
  partialPrefetching: true,
  redirects() {
    if (process.env.NEXT_PUBLIC_API_MODE === "mock") return [];
    return [
      { source: "/", destination: "/app", permanent: false },
      { source: "/brand/:path*", destination: "/app", permanent: false },
      { source: "/app/transfer/:path*", destination: "/app", permanent: false },
      { source: "/app/ttt", destination: "/app/emergency/fund", permanent: false },
      { source: "/app/debit/shortage", destination: "/app/plan", permanent: false },
      { source: "/app/emergency/essentials", destination: "/app/emergency/fund", permanent: false },
      { source: "/app/risk/calculating", destination: "/app/risk/result", permanent: false },
    ];
  },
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
