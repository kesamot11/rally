import './globals.css';
import Rally from './rally';

export const metadata = {
  title: 'Rally',
  icons: { icon: "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ccircle cx='50' cy='50' r='48' fill='%23ff5630'/%3E%3Ctext x='50' y='70' font-size='58' text-anchor='middle' fill='white' font-family='Arial,sans-serif' font-weight='700'%3ER%3C/text%3E%3C/svg%3E" },
};

export default function RootLayout({ children }) {
  return <html lang="en" data-scroll-behavior="smooth"><body><Rally />{children}</body></html>;
}
