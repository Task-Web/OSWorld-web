import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  env: { NEXT_PUBLIC_BASE_PATH: process.env.NEXT_PUBLIC_BASE_PATH || "" },
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || "",
  // Enable standalone output for Docker builds
  output: "standalone",
  // Enable server actions for form handling
  experimental: {
    serverActions: {
      bodySizeLimit: "10mb",
    },
  },
};

export default nextConfig;
