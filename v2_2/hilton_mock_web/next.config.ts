import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Bake only these non-secret public settings into both browser and server.
  env: {
    NEXT_PUBLIC_COOKIE_NAME: process.env.COOKIE_NAME || "northbridge_user_id",
    NEXT_PUBLIC_COOKIE_MAX_AGE: process.env.COOKIE_MAX_AGE || "2592000",
  },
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
