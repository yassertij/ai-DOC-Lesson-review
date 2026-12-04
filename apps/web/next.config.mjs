const api = process.env.API_URL ?? "http://localhost:8000";

export default {
  async redirects() {
    return [{ source: "/", destination: "/fr", permanent: false }];
  },
  // Same-origin API calls keep the session cookie first-party (SameSite=Lax).
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${api}/api/v1/:path*` }];
  },
};
