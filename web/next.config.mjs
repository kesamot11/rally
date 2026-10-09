const backend = process.env.RALLY_API_URL || 'http://127.0.0.1:8000';

export default {
  agentRules: false,
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${backend}/:path*` }];
  },
};
