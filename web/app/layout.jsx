import { Sofia_Sans, Sofia_Sans_Extra_Condensed } from 'next/font/google';
import './globals.css';
import Rally from './rally';

// Both cuts are downloaded when the app is built and served from our own address, so a
// visitor's browser never talks to Google. globals.css reads them as --font-text/--font-display.
const text = Sofia_Sans({ subsets: ['latin', 'latin-ext'], variable: '--font-text', display: 'swap' });
const display = Sofia_Sans_Extra_Condensed({ subsets: ['latin', 'latin-ext'], variable: '--font-display', display: 'swap' });

// The tab icon is app/icon.svg (Next picks the file up by name): the logo's squash ball.
export const metadata = { title: 'Rally' };

// Runs before the first paint so the page never flashes the wrong theme: the saved choice wins,
// otherwise the system setting. rally.jsx reads the result back from <html data-theme>.
const THEME_SCRIPT = "try{var t=localStorage.getItem('rally_theme');document.documentElement.dataset.theme=t==='dark'||t==='light'?t:matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}catch(e){}";

export default function RootLayout({ children }) {
  return <html lang="en" className={`${text.variable} ${display.variable}`} suppressHydrationWarning>
    <head><script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} /></head>
    <body><Rally />{children}</body>
  </html>;
}
