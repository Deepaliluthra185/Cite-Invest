import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  ...(process.env.NEXT_EXPORT === "1"
    ? { output: "export", trailingSlash: true }
    : {}),
};

export default nextConfig;
