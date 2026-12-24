import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Emits a minimal server bundle for the Docker image.
  output: "standalone",
};

export default nextConfig;
