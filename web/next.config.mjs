const backend = process.env.RALLY_API_URL || 'http://127.0.0.1:8000';
const production = process.env.NODE_ENV === 'production';

// What the page may load and talk to. The sign-in token lives in localStorage, so the point is
// that a script that somehow got into the page can't fetch code from elsewhere or send the
// token anywhere but here. Photon is the address suggestions on the club registration form.
// ponytail: scripts and styles allow 'unsafe-inline', because Next puts its page data in inline
// scripts and layout.jsx sets the theme in one. A nonce per request (in middleware) would drop
// it, at the price of rendering every page on the server.
const contentPolicy = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self'",
  "connect-src 'self' https://photon.komoot.io",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');

const securityHeaders = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  // No other site may show the app in a frame (clickjacking); frame-ancestors says the same.
  { key: 'X-Frame-Options', value: 'DENY' },
  // Links from e-mails carry a one-time token in the address; never pass an address on.
  { key: 'Referrer-Policy', value: 'no-referrer' },
  { key: 'Permissions-Policy', value: 'geolocation=(self), camera=(), microphone=(), payment=()' },
  // Only in a production build: the dev server needs eval, and HSTS means nothing over plain http.
  ...(production ? [
    { key: 'Content-Security-Policy', value: contentPolicy },
    { key: 'Strict-Transport-Security', value: 'max-age=31536000' },
  ] : []),
];

export default {
  agentRules: false,
  poweredByHeader: false,
  async headers() {
    return [{ source: '/:path*', headers: securityHeaders }];
  },
  async rewrites() {
    return [{ source: '/api/:path*', destination: `${backend}/:path*` }];
  },
};
