/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Emits a minimal server bundle, which the Dockerfile's runtime stage copies.
  output: 'standalone',
  poweredByHeader: false,
  compress: true,

  images: {
    // Course images are served from the institute's WordPress host.
    remotePatterns: [{ protocol: 'https', hostname: 'mftshiraz.ir' }],
    formats: ['image/avif', 'image/webp'],
  },

  eslint: { ignoreDuringBuilds: false },
  typescript: { ignoreBuildErrors: false },

  async rewrites() {
    // In development the API runs on a separate port; proxying keeps requests
    // same-origin so no CORS configuration is needed locally. In production
    // nginx performs this routing instead.
    if (process.env.NODE_ENV === 'development') {
      return [
        {
          source: '/api/:path*',
          destination: `${process.env.INTERNAL_API_URL ?? 'http://localhost:8000'}/api/:path*`,
        },
      ];
    }
    return [];
  },
};

export default nextConfig;
