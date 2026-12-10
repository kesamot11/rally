'use client';

import { useCallback, useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import Link from 'next/link';
import { api } from '../lib/api';
import { tie, tr, translateApiError } from '../lib/i18n';
import { privacyText } from '../lib/privacy';
import { BLANK_SET, pickSet, setFilled, setsWon } from '../lib/sets';

const SPORTS = ['squash', 'badminton', 'table_tennis'];
const TOKEN_KEY = 'rally_token';
const NAV = [['league', 'nav_league'], ['standings', 'nav_standings'], ['history', 'nav_history'], ['settings', 'nav_settings']];

// ---------------------------------------------------------------- small pieces

// One stroke style for every icon, so they read as a set. Paths are drawn on a 24px grid.
const ICONS = {
  check: '<path d="m5 12.500 4.500 4.500L19 7.500"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  chevron: '<path d="m9 6 6 6-6 6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500 19 19M19 5l-1.500 1.500M6.500 17.500 5 19"/>',
  moon: '<path d="M20 14.500A8 8 0 0 1 9.500 4a8 8 0 1 0 10.500 10.500z"/>',
  logout: '<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4M15 8l4 4-4 4M19 12H9"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8M16 7l3 3M14 9l2 2"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4.500 20.500a7.500 7.500 0 0 1 15 0"/>',
  pin: '<path d="M12 21s7-6.200 7-11.500A7 7 0 0 0 5 9.500C5 14.800 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/>',
};
function Ic({ name, size = 20 }) {
  return <svg className="ic" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.800" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: ICONS[name] }} />;
}
// The logo: a squash ball, black with two dots in the club's red.
function Ball() {
  return <span className="ball" aria-hidden="true" />;
}
function initials(name) {
  const parts = (name || '?').trim().split(/\s+/);
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : '')).toUpperCase();
}
const firstName = (name) => (name || '').trim().split(/\s+/)[0];
// Three letters of the surname, the way a scoreboard shortens a player: "Dvořák" is DVO.
const surname = (name) => (name || '?').trim().split(/\s+/).pop();
const code = (name) => surname(name).slice(0, 3).toUpperCase();
// The one mark for "this is you", used after the name wherever players are listed.
function You({ T }) {
  return <em className="you">{T('you_word')}</em>;
}
function Empty({ children }) {
  return <p className="empty">{children}</p>;
}
function Loading() {
  return <div className="loading" role="status"><i /><i /></div>;
}
function SportTabs({ sports, selected, onSelect, T, all = false }) {
  return <div className="seg">
    {(all ? [''].concat(sports) : sports).map((sport) =>
      <button key={sport} type="button" className={sport === selected ? 'on' : ''} onClick={() => onSelect(sport)}>
        {sport ? T(`sport_${sport}`) : T('filter_all_sports')}
      </button>)}
  </div>;
}

const locale = (lang) => (lang === 'cs' ? 'cs-CZ' : 'en-US');
const pad = (n) => String(n).padStart(2, '0');
// Short weekday + date, with non-breaking spaces so "9. 12." never wraps in the middle.
function formatDay(iso, lang) {
  return new Date(iso).toLocaleDateString(locale(lang), { weekday: 'short', month: 'short', day: 'numeric' }).replace(/ /g, ' ');
}
// Relative time from the browser's own tables: "za 4 dny" / "in 4 days", "před 2 hodinami" / "2 hours ago".
function relative(iso, lang) {
  const ms = new Date(iso).getTime() - Date.now(), abs = Math.abs(ms);
  const [n, unit] = abs >= 86400000 ? [ms / 86400000, 'day'] : abs >= 3600000 ? [ms / 3600000, 'hour'] : [ms / 60000, 'minute'];
  return new Intl.RelativeTimeFormat(locale(lang), { numeric: 'auto' }).format(Math.trunc(n), unit).replace(/ /g, ' ');
}
const left = (iso, lang, T) => (new Date(iso).getTime() <= Date.now() ? T('left_over') : relative(iso, lang));
// A deadline turns red in its last two days.
const soon = (iso) => new Date(iso).getTime() - Date.now() < 48 * 3600000;
// A Czech date ends in a full stop ("9. 12."); at the end of a sentence that would make two.
const tidy = (text) => text.replace(/\.\.(?!\.)/g, '.');
const signed = (n) => (n > 0 ? `+${n}` : `−${Math.abs(n)}`);
// "1 zápas / 2 zápasy / 5 zápasů": the browser knows which form a number takes in each language.
const plural = (T, lang, key, n, vars) => T(`${key}_${new Intl.PluralRules(lang).select(n)}`, { n, ...vars });
function countdown(iso, T) {
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 0) return T('countdown_resolving');
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
  return h ? T('countdown_hours', { h, m }) : T('countdown_minutes', { m });
}
function formValues(event) {
  return Object.fromEntries(new FormData(event.currentTarget));
}

// ---------------------------------------------------------------- match maths (display only)

const counts = (m) => m.status === 'confirmed' || m.status === 'auto_confirmed';
const involves = (m, userId) => m.reporter_id === userId || m.opponent_id === userId;
// Sets won by each side, seen from `playerId`: [theirs, the other player's].
function setTally(match, playerId) {
  let mine = 0, other = 0;
  for (const set of match.sets) {
    if ((set.reporter_points > set.opponent_points) === (match.reporter_id === playerId)) mine++; else other++;
  }
  return [mine, other];
}
// Points of one set in the same orientation.
const setPoints = (match, set, playerId) => (match.reporter_id === playerId ? [set.reporter_points, set.opponent_points] : [set.opponent_points, set.reporter_points]);
// Last results of a player, oldest first, true = win. `matches` comes newest first from the API.
function formOf(matches, userId, n = 5) {
  return matches.filter((m) => counts(m) && involves(m, userId)).slice(0, n).map((m) => m.winner_id === userId).reverse();
}
// Last five results as dots, newest on the right. Slots not played yet keep their place, unseen, so rows line up.
function Form({ results, only }) {
  const slots = only ? results : [...Array(Math.max(0, 5 - results.length)).fill(null), ...results];
  return <span className="streak">{slots.map((won, i) => <i key={i} className={won == null ? '' : won ? 'w' : 'l'} />)}</span>;
}
// ---------------------------------------------------------------- app shell

export default function Rally() {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState(null);
  const [ready, setReady] = useState(false);
  const [lang, setLang] = useState('en');
  const [theme, setTheme] = useState('light');
  const [menu, setMenu] = useState(false);
  const [message, setMessage] = useState(null);
  const [reporting, setReporting] = useState(null);
  const [newPassword, setNewPassword] = useState(false);
  const [account, setAccount] = useState(false);
  // What the server offers before anybody is signed in (GET /meta).
  const [meta, setMeta] = useState({ mail: false, venue_signup: true });
  const [reload, setReload] = useState(0);
  // Results waiting for my confirmation; the League view reports the number, the tab shows a dot.
  const [todo, setTodo] = useState(0);

  const T = useCallback((key, vars) => tr(lang, key, vars), [lang]);
  const notify = useCallback((text, type = 'info') => setMessage({ text, type, id: Date.now() }), []);
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(null), 4000);
    return () => clearTimeout(timer);
  }, [message]);
  useEffect(() => {
    const savedLang = localStorage.getItem('rally_lang');
    setLang(savedLang === 'en' || savedLang === 'cs' ? savedLang : navigator.language.toLowerCase().startsWith('cs') ? 'cs' : 'en');
    // The theme is already on <html>: the inline script in layout.jsx sets it before the first paint.
    setTheme(document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light');
    api('/meta').then(setMeta).catch(() => {});
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) { setReady(true); return; }
    Promise.all([api('/users/me', { token }), api('/venue', { token }), api('/users', { token })])
      .then(([me, venue, users]) => setSession({ token, me, venue, users }))
      .catch(() => localStorage.removeItem(TOKEN_KEY))
      .finally(() => setReady(true));
  }, []);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => { setMenu(false); }, [pathname]);
  // Preferences are saved when the user changes them, not from an effect: an effect also runs once
  // with the defaults above and would overwrite what was saved.
  // The server keeps the language too: it writes e-mails in it.
  const changeLang = (value) => {
    setLang(value); localStorage.setItem('rally_lang', value);
    if (session) api('/users/me', { token: session.token, method: 'PATCH', body: { lang: value } }).catch(() => {});
  };
  const changeTheme = (value) => { setTheme(value); document.documentElement.dataset.theme = value; localStorage.setItem('rally_theme', value); };

  const request = useCallback((path, options = {}) => api(path, {
    ...options,
    token: options.auth === false ? undefined : session?.token,
    lang,
  }), [session?.token, lang]);
  const fail = useCallback((error) => notify(translateApiError(lang, error.message), 'error'), [lang, notify]);
  const refreshMe = useCallback(async () => {
    const me = await request('/users/me');
    setSession((old) => ({ ...old, me }));
    return me;
  }, [request]);
  const updateVenue = useCallback((venue) => setSession((old) => ({ ...old, venue })), []);
  const login = async (token) => {
    localStorage.setItem(TOKEN_KEY, token);
    try {
      const [me, venue, users] = await Promise.all([
        api('/users/me', { token, lang }), api('/venue', { token, lang }), api('/users', { token, lang }),
      ]);
      setSession({ token, me, venue, users });
      if (me.lang !== lang) api('/users/me', { token, method: 'PATCH', body: { lang } }).catch(() => {});
      router.push('/league');
      notify(T('toast_welcome', { name: firstName(me.name) }));
    } catch (error) {
      localStorage.removeItem(TOKEN_KEY);
      throw error;
    }
  };
  const leave = () => {
    localStorage.removeItem(TOKEN_KEY);
    setSession(null); setMenu(false); setTodo(0); setAccount(false);
    router.push('/auth/players');
  };
  const logout = () => {
    // The server forgets the session too; if that call fails it expires on its own.
    request('/auth/logout', { method: 'POST' }).catch(() => {});
    leave();
  };

  const route = pathname.split('/')[1] || 'league';
  // The privacy page is open to everybody, signed in or not.
  const privacy = route === 'privacy';
  const requestedView = ['league', 'standings', 'history', 'settings'].includes(route) ? route : 'league';
  const view = session && requestedView === 'settings' && session.me.role !== 'admin' ? 'league' : requestedView;
  useEffect(() => {
    if (!ready || !session || privacy) return;
    if (route === 'auth' || route !== requestedView || view !== requestedView) {
      router.replace('/league');
    }
  }, [ready, session, privacy, route, requestedView, view, router]);

  return <>
    <div className="toasts" aria-live="polite">
      {message && <div key={message.id} className={`toast${message.type === 'error' ? ' toast-error' : ''}`}>{message.text}</div>}
    </div>
    <header className="top"><div className="top-in">
      <Link href={session ? '/league' : '/auth/players'} className="wordmark">rally<Ball /></Link>
      {session && <span className="club">{session.venue.name}</span>}
      {session && <nav className="tabs">
        {NAV.filter(([name]) => name !== 'settings' || session.me.role === 'admin')
          .map(([name, key]) => <Link key={name} href={`/${name}`} className={view === name && !privacy ? 'on' : ''}>
            {T(key)}
            {name === 'league' && todo > 0 && <i className="tab-dot" aria-label={plural(T, lang, 'to_confirm', todo)} />}
          </Link>)}
      </nav>}
      {session && <div className="menu">
        <button type="button" className="menu-btn" aria-expanded={menu} aria-label={session.me.name} onClick={() => setMenu((open) => !open)}>
          <span className="av" aria-hidden="true">{initials(session.me.name)}</span>
        </button>
        {menu && <><div className="menu-scrim" onClick={() => setMenu(false)} />
          <div className="menu-pop">
            <p className="menu-name">{session.me.name}</p><p className="menu-mail">{session.me.email}</p>
            <div className="menu-row"><span>{T('pref_lang')}</span><div className="seg" role="group" aria-label={T('pref_lang')}>
              {['cs', 'en'].map((value) => <button key={value} type="button" className={lang === value ? 'on' : ''} onClick={() => changeLang(value)}>{value.toUpperCase()}</button>)}
            </div></div>
            <div className="menu-row"><span>{T('pref_theme')}</span><div className="seg" role="group" aria-label={T('pref_theme')}>
              <button type="button" className={theme === 'light' ? 'on' : ''} onClick={() => changeTheme('light')} aria-label={T('pref_light')}><Ic name="sun" size={16} /></button>
              <button type="button" className={theme === 'dark' ? 'on' : ''} onClick={() => changeTheme('dark')} aria-label={T('pref_dark')}><Ic name="moon" size={16} /></button>
            </div></div>
            <button type="button" className="menu-item" onClick={() => { setMenu(false); setAccount(true); }}><Ic name="user" size={18} />{T('btn_account')}</button>
            <button type="button" className="menu-item" onClick={() => { setMenu(false); setNewPassword(true); }}><Ic name="key" size={18} />{T('btn_change_password')}</button>
            <button type="button" className="menu-item" onClick={logout}><Ic name="logout" size={18} />{T('btn_logout')}</button>
          </div></>}
      </div>}
    </div></header>
    <main id="app">
      {!ready ? null : privacy ? <Privacy meta={meta} session={session} T={T} lang={lang} /> : !session ? <Auth club={pathname === '/auth/club'} route={pathname} meta={meta} request={request} login={login} T={T} lang={lang} theme={theme} changeLang={changeLang} changeTheme={changeTheme} /> :
        view === 'league' ? <League key={reload} session={session} request={request} refreshMe={refreshMe} T={T} lang={lang} fail={fail} notify={notify} report={setReporting} setTodo={setTodo} /> :
        view === 'standings' ? <Standings session={session} request={request} T={T} lang={lang} fail={fail} /> :
        view === 'history' ? <History session={session} request={request} T={T} lang={lang} fail={fail} notify={notify} /> :
        view === 'settings' ? <Settings session={session} request={request} T={T} lang={lang} fail={fail} notify={notify} updateVenue={updateVenue} /> : null}
    </main>
    {account && session && <AccountModal session={session} meta={meta} request={request} refreshMe={refreshMe} T={T} lang={lang} notify={notify}
      onClose={() => setAccount(false)} onDeleted={() => { leave(); notify(T('toast_account_deleted')); }} />}
    {newPassword && session && <PasswordModal request={request} T={T} lang={lang} notify={notify} onClose={() => setNewPassword(false)} />}
    {reporting && session && <MatchModal pairing={reporting} request={request} T={T} lang={lang} onClose={() => setReporting(null)} onSaved={() => setReload((n) => n + 1)} />}
  </>;
}

// ---------------------------------------------------------------- auth

function Auth({ club, route, meta, request, login, T, lang, theme, changeLang, changeTheme }) {
  const [tab, setTab] = useState('login');
  // The address a confirmation link was just mailed to; while set, the page says so.
  const [sentTo, setSentTo] = useState(null);
  const [error, setError] = useState('');
  const [choice, setChoice] = useState(null);
  const [code, setCode] = useState('');
  const [address, setAddress] = useState('');
  const [addresses, setAddresses] = useState([]);
  const [coords, setCoords] = useState(null);
  const [locationStatus, setLocationStatus] = useState('');
  useEffect(() => { setTab('login'); setError(''); setChoice(null); }, [club]);
  // An invite link (/auth/players?code=...) opens the join form with the code filled in.
  useEffect(() => {
    const invite = new URLSearchParams(window.location.search).get('code');
    if (invite) { setCode(invite); setTab('join'); }
  }, []);
  // Links from e-mails: /auth/verify?token=... confirms the address and signs in at once,
  // /auth/reset?token=... shows the form for a new password.
  const linkToken = () => new URLSearchParams(window.location.search).get('token') || '';
  useEffect(() => {
    if (route !== '/auth/verify') return;
    request('/auth/verify-email', { method: 'POST', auth: false, body: { token: linkToken() } })
      .then((result) => login(result.token)).catch((err) => setError(translateApiError(lang, err.message)));
    // only when the page opens: the link works once
  }, [route]);
  // Signing in and both registrations end the same way: a session, or "open the link we sent".
  const enter = async (result, email) => {
    if (result.verify_email) { setSentTo(email); return; }
    await login(result.token);
  };
  const onForgot = async (event) => {
    event.preventDefault(); setError('');
    try {
      await request('/auth/forgot-password', { method: 'POST', auth: false, body: { email: formValues(event).email } });
      setTab('forgot-sent');
    } catch (err) { setError(translateApiError(lang, err.message)); }
  };
  const onReset = async (event) => {
    event.preventDefault(); setError('');
    try {
      const result = await request('/auth/reset-password', { method: 'POST', auth: false, body: { token: linkToken(), new_password: formValues(event).password } });
      await login(result.token);
    } catch (err) { setError(translateApiError(lang, err.message)); }
  };
  useEffect(() => {
    if (coords || address.trim().length < 3) { setAddresses([]); return; }
    const timer = setTimeout(() => fetch(`https://photon.komoot.io/api/?q=${encodeURIComponent(address.trim())}&limit=8`)
      .then((r) => r.json()).then((data) => {
        const seen = new Set();
        const features = data.features || [];
        if (/\d/.test(address)) features.sort((a, b) => Number(!!b.properties.housenumber) - Number(!!a.properties.housenumber));
        setAddresses(features.map((f) => {
          const p = f.properties;
          return { label: [[p.street, p.housenumber].filter(Boolean).join(' ') || p.name, p.city, p.country].filter(Boolean).join(', '), coords: f.geometry.coordinates };
        }).filter((item) => { if (seen.has(item.label)) return false; seen.add(item.label); return true; }).slice(0, 5));
      }).catch(() => setAddresses([])), 350);
    return () => clearTimeout(timer);
  }, [address, coords]);
  const onLogin = async (event, venue = null) => {
    if (event) event.preventDefault();
    setError('');
    const credentials = venue ? choice.credentials : formValues(event);
    try {
      const result = await request('/auth/login', { method: 'POST', auth: false, body: { email: credentials.email, password: credentials.password, ...(venue ? { venue_id: venue } : {}) } });
      if (result.choose_venue) { setChoice({ credentials, venues: result.venues }); return; }
      setChoice(null);
      await enter(result, credentials.email);
    } catch (err) { setError(translateApiError(lang, err.message)); }
  };
  const onRegister = async (event) => {
    event.preventDefault(); setError('');
    const values = formValues(event);
    try {
      if (club) {
        const result = await request('/venues/register', { method: 'POST', auth: false, body: {
          venue_name: values.venue_name, name: values.name, email: values.email, password: values.password,
          phone: values.phone || null, address: address || null,
          latitude: coords?.lat ?? null, longitude: coords?.lon ?? null, lang,
        } });
        await enter(result, values.email);
      } else {
        const result = await request('/auth/register', { method: 'POST', auth: false, body: {
          invite_code: code, name: values.name, email: values.email, password: values.password, phone: values.phone || null, lang,
        } });
        await enter(result, values.email);
      }
    } catch (err) { setError(translateApiError(lang, err.message)); }
  };
  const useLocation = () => {
    if (!navigator.geolocation) { setLocationStatus(T('location_unsupported')); return; }
    setLocationStatus(T('location_locating'));
    navigator.geolocation.getCurrentPosition((position) => {
      const lat = position.coords.latitude, lon = position.coords.longitude;
      setCoords({ lat, lon }); setLocationStatus(T('location_captured', { lat: lat.toFixed(4), lng: lon.toFixed(4) }));
    }, () => setLocationStatus(T('location_denied')));
  };
  const swap = (next) => { setTab(next); setError(''); setSentTo(null); };
  // What the left side shows: one of the e-mail steps, or the tab the visitor picked.
  const mode = sentTo ? 'sent' : route === '/auth/verify' ? 'verify' : route === '/auth/reset' ? 'reset' : tab;
  const TITLES = { login: 'tab_login', join: 'tab_join_venue', newvenue: 'tab_new_venue', sent: 'verify_title', verify: 'verify_wait', reset: 'reset_title', forgot: 'forgot_title', 'forgot-sent': 'forgot_title' };
  const back = <p><Link className="link" href="/auth/players" onClick={() => swap('login')}>{T('btn_back_login')}</Link></p>;
  return <section className="auth"><div className="auth-side"><div className="auth-box">
      <h1 className="title auth-title">{T(TITLES[mode])}</h1>
      {mode === 'sent' ? <><p className="hint">{T('verify_sent', { email: sentTo })}</p><div className="auth-alt">{back}</div></>
      : mode === 'verify' ? <>{error ? <p className="form-error">{error}</p> : <Loading />}<div className="auth-alt">{back}</div></>
      : mode === 'reset' ? <><form className="form" onSubmit={onReset}>
        <label><span>{T('label_new_password')}</span><input type="password" name="password" required minLength={8} autoComplete="new-password" /><small>{T('register_hint')}</small></label>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit">{T('btn_save')}</button>
      </form><div className="auth-alt">{back}</div></>
      : mode === 'forgot-sent' ? <><p className="hint">{T('forgot_sent')}</p><div className="auth-alt">{back}</div></>
      : mode === 'forgot' ? <><form className="form" onSubmit={onForgot}>
        <label><span>{T('label_email')}</span><input type="email" name="email" required autoComplete="email" placeholder={T('ph_email')} /><small>{T('forgot_hint')}</small></label>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit">{T('btn_send_link')}</button>
      </form><div className="auth-alt">{back}</div></>
      : <>{tab === 'login' ? <form className="form" onSubmit={onLogin}>
        <label><span>{T('label_email')}</span><input type="email" name="email" required autoComplete="email" placeholder={T('ph_email')} /></label>
        <label><span>{T('label_password')}</span><input type="password" name="password" required autoComplete="current-password" />
          {meta.mail && <small><button type="button" className="link" onClick={() => swap('forgot')}>{T('forgot_link')}</button></small>}</label>
        {choice && <div className="choice"><p className="form-hint">{T('choose_venue_hint')}</p>
          {choice.venues.map((v) => <button key={v.id} type="button" className="btn btn-line" onClick={() => onLogin(null, v.id)}>{v.name}</button>)}
        </div>}
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit">{T('btn_login')}</button>
      </form> : <form className="form" onSubmit={onRegister}>
        {club && <label><span>{T('label_venue_name')}</span><input type="text" name="venue_name" required /></label>}
        <label><span>{T(club ? 'label_your_name' : 'label_name')}</span><input type="text" name="name" required autoComplete="name" /></label>
        {!club && <label><span>{T('label_invite_code')}</span><input type="text" value={code} onChange={(e) => setCode(e.target.value)} required autoComplete="off" autoCapitalize="characters" spellCheck={false} /><small>{T('invite_code_hint')}</small></label>}
        <label><span>{T('label_email')}</span><input type="email" name="email" required autoComplete="email" placeholder={T('ph_email')} /></label>
        <label><span>{T('label_password')}</span><input type="password" name="password" required minLength={8} autoComplete="new-password" /><small>{T('register_hint')}</small></label>
        <label><span>{T('label_phone')}</span><input type="tel" name="phone" autoComplete="tel" /><small>{T('phone_hint')}</small></label>
        {club && <><label><span>{T('label_address')}</span><div className="combobox">
          <input value={address} onChange={(e) => { setAddress(e.target.value); setCoords(null); }} placeholder={T('address_search_placeholder')} autoComplete="off" />
          {!!addresses.length && <div className="combobox-list">{addresses.map((item) =>
            <div key={item.label} className="combobox-item" onMouseDown={(e) => { e.preventDefault(); setAddress(item.label); setCoords({ lon: item.coords[0], lat: item.coords[1] }); setAddresses([]); }}>{item.label}</div>)}</div>}
        </div></label>
        <button type="button" className="btn btn-s btn-line" onClick={useLocation}><Ic name="pin" size={16} />{T('btn_use_location')}</button>
        {locationStatus && <p className="form-hint">{locationStatus}</p>}</>}
        <p className="form-hint">{T('privacy_note')} <Link className="link" href="/privacy" target="_blank">{T('privacy_link')}</Link></p>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit">{T(club ? 'btn_register_venue' : 'btn_join_venue')}</button>
      </form>}
      <div className="auth-alt">
        <p>{tab === 'login'
          ? <>{T('auth_no_account')} <button type="button" className="link" onClick={() => swap(club ? 'newvenue' : 'join')}>{T(club ? 'tab_new_venue' : 'tab_join_venue')}</button></>
          : <>{T('auth_have_account')} <button type="button" className="link" onClick={() => swap('login')}>{T('tab_login')}</button></>}</p>
        {(club || meta.venue_signup) && <p>{T(club ? 'auth_ask_player' : 'auth_ask_club')} <Link className="link" href={club ? '/auth/players' : '/auth/club'}>{T(club ? 'auth_go_player' : 'auth_go_club')}</Link></p>}
      </div></>}
      <p className="auth-foot">
        <button type="button" onClick={() => changeLang(lang === 'cs' ? 'en' : 'cs')}>{lang === 'cs' ? 'English' : 'Česky'}</button>
        <button type="button" onClick={() => changeTheme(theme === 'dark' ? 'light' : 'dark')}>{T(theme === 'dark' ? 'pref_light' : 'pref_dark')}</button>
        <Link href="/privacy">{T('privacy_title')}</Link>
      </p>
  </div></div><AuthArt T={T} lang={lang} /></section>;
}
// A squash court from above, to scale (100 px per metre): the front wall is the left edge, the floor
// is 9.75 m long and 6.4 m wide, the short line is 5.44 m from the front wall, the half-court line
// runs from it to the back wall and a 1.6 m service box sits against each side wall. The page shows
// only as much of it as fits, so it runs off the right and bottom edges.
function Court() {
  return <svg className="court" viewBox="0 0 975 640" fill="none" stroke="currentColor" strokeWidth="5" aria-hidden="true">
    <rect x="2.500" y="2.500" width="970" height="635" /><path d="M544 0V640M544 320H975M544 160H704V0M544 480H704V640" />
  </svg>;
}
function AuthArt({ T, lang }) {
  const sunday = new Intl.DateTimeFormat(locale(lang), { weekday: 'long' }).format(new Date(2024, 0, 7));
  return <div className="auth-art">
    <div className="court-wrap" aria-hidden="true"><div className="court-box">
      <Court />
      <span className="ball court-ball" />
      <div className="promo">
        <div className="promo-stub"><span>{T('round_word')}</span><b className="d">07</b><b>{T('format_tag_draw')}</b><span>{T('until', { date: sunday })}</span></div>
        <div className="promo-body"><span className="promo-av">PN</span><div><b>Petra Nová</b><span>1548, {T('gap_above', { n: 25 })}</span><span>{T('h2h_none')}</span></div></div>
      </div>
    </div></div>
  </div>;
}


// ---------------------------------------------------------------- league

const isMine = (p, meId) => p.player_a_id === meId || p.player_b_id === meId;
// What a pairing has to be played by: a knockout runs stage by stage, everything else until the round ends.
const dueOf = (round) => (round.format === 'knockout' && round.stage_deadline ? round.stage_deadline : round.play_deadline);
// Matches played and matches there will be in a round. A bracket's later stages don't exist yet,
// so its matches are counted from its size: n first-stage slots make 2n - 1 matches, minus the byes.
function progress(round) {
  const real = round.pairings.filter((p) => p.status !== 'bye');
  const total = round.format === 'knockout' && round.pairings.length
    ? 2 * round.pairings.filter((p) => p.stage === 1).length - 1 - (round.pairings.length - real.length) : real.length;
  return [real.filter((p) => p.status === 'played').length, total];
}
// How far a round is, as a bar and "10/21".
function Progress({ round, T }) {
  const [done, total] = progress(round);
  return total > 0 && <span className="round-prog"><span className="round-bar"><i style={{ width: `${(done / total) * 100}%` }} /></span><span className="desk-only">{T('round_progress', { done, total })}</span><span className="touch-only">{done}/{total}</span></span>;
}
// Where I stand: the players right above and below me, and how far the next place is.
function Position({ me, standings, matches, T, lang }) {
  const at = standings.findIndex((s) => s.user_id === me.id);
  if (at < 0) return null;
  const from = Math.max(0, Math.min(at - 1, standings.length - 3));
  const mine = standings[at], above = standings[at - 1];
  // compared as shown: two players on the same rounded rating are a fraction of a point apart
  const gap = above ? Math.round(above.rating) - Math.round(mine.rating) : 0;
  return <div className="pos">
    <h2 className="head">{T('pos_title')}<Link href="/standings">{T('pos_all')}</Link></h2>
    <ol className="pos-rows">{standings.slice(from, from + 3).map((r) => <li key={r.user_id} className={r.user_id === me.id ? 'is-me' : ''}>
      <b className="d">{r.rank}</b><span>{r.name}</span>{r.user_id === me.id && <You T={T} />}<Form results={formOf(matches, r.user_id)} /><b className="d">{Math.round(r.rating)}</b>
    </li>)}</ol>
    <p className="pos-note">{!above ? T('pos_first') : gap > 0 ? plural(T, lang, 'pos_next', gap, { name: above.name }) : T('pos_close', { name: above.name })}</p>
  </div>;
}

function League({ session, request, refreshMe, T, lang, fail, notify, report, setTodo }) {
  const { me, venue } = session;
  const [sport, setSport] = useState(venue.enabled_sports[0]);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      // ponytail: every match of the sport is fetched to show scores, form and rating changes.
      // Give /matches a limit (or a per-round endpoint) once a club has thousands of them.
      const [rounds, matches, standings, pending] = await Promise.all([
        request(`/league/rounds?sport=${sport}`), request(`/matches?sport=${sport}`),
        request(`/league/standings?sport=${sport}`), request(`/matches?user_id=${me.id}&status=pending`),
      ]);
      const needs = pending.filter((m) => m.opponent_id === me.id);
      setData({ rounds, matches, standings, needs });
      // ponytail: the dot on the League tab is only as fresh as the last visit to this page.
      setTodo(needs.length);
    } catch (error) { fail(error); }
  }, [request, sport, me.id, fail, setTodo]);
  useEffect(() => { load(); }, [load]);
  // Every button on this page is "call one endpoint, then reload what's on screen".
  const act = async (path, method, toast) => {
    setBusy(true);
    try {
      await request(path, { method });
      await refreshMe(); await load();
      notify(T(toast));
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  if (!data) return <section className="page"><Loading /></section>;

  const { rounds, matches, standings, needs } = data;
  const P = (key, n) => plural(T, lang, key, n);
  const names = new Map(session.users.map((u) => [u.id, u.name]));
  const standing = new Map(standings.map((s) => [s.user_id, s]));
  const matchById = new Map(matches.map((m) => [m.id, m]));
  // Sets won in a pairing's match, seen from `playerId`; null until a result is in.
  const scoreOf = (p, playerId = p.player_a_id) => {
    const match = matchById.get(p.match_id);
    return match && match.status !== 'voided' ? setTally(match, playerId) : null;
  };
  // My last counted match against somebody, as [my sets, theirs]; matches come newest first.
  const lastMeeting = (oppId) => {
    const match = matches.find((m) => counts(m) && involves(m, me.id) && involves(m, oppId));
    return match ? setTally(match, me.id) : null;
  };
  const byNumber = (a, b) => a.number - b.number;
  const playing = rounds.filter((r) => r.status === 'playing').sort(byNumber);
  const past = rounds.filter((r) => r.status === 'finished').sort((a, b) => b.number - a.number);
  const signup = rounds.find((r) => r.status === 'signup');
  // One slip per round I still have something to settle in, the nearest deadline first. A draw
  // round has one match on it, a group one per opponent, a knockout only the stage being played.
  const tickets = playing.map((round) => ({
    round,
    ps: round.pairings.filter((p) => isMine(p, me.id) && ['open', 'reported', 'bye'].includes(p.status) && (round.format !== 'knockout' || p.stage === round.stage)),
  })).filter((t) => t.ps.length).sort((a, b) => new Date(dueOf(a.round)) - new Date(dueOf(b.round)));
  const toPlay = tickets.reduce((n, t) => n + t.ps.filter((p) => p.status === 'open').length, 0);
  const log = (round) => (p, opponentName) => report({ id: p.id, opponentName, bestOf: round.format_sets });
  const section = (round) => <RoundSection key={round.id} round={round} me={me} scoreOf={scoreOf} log={log(round)} T={T} lang={lang} />;
  const toggleSignup = () => act(`/league/rounds/${signup.id}/signup`, signup.signed_up ? 'DELETE' : 'POST', signup.signed_up ? 'toast_round_left' : 'toast_round_joined');
  const joinable = signup && !signup.signed_up;

  return <section className="page">
    <header className="lead lead-row">
      <div>
        <h1 className="title">{toPlay ? P('to_play', toPlay) : T('to_play_none')}</h1>
        {needs.length > 0 && <p className="lead-sub">{P('to_confirm', needs.length)}</p>}
      </div>
      {venue.enabled_sports.length > 1 && <SportTabs sports={venue.enabled_sports} selected={sport} onSelect={setSport} T={T} />}
    </header>

    <div className="cols">
      <div className="main">
        {needs.length > 0 && <div className="needs">
          <h2 className="sub-title">{T('panel_needs_title')}</h2>
          {needs.map((m) => {
            const [mineSets, theirSets] = setTally(m, me.id);
            return <div key={m.id} className="need">
              <span className="need-score d">{mineSets}:{theirSets}</span>
              <div className="need-body">
                <b>{T(m.winner_id === me.id ? 'match_title_you_beat' : 'match_title_beat_you', { name: names.get(m.reporter_id) || `#${m.reporter_id}` })}</b>
                <span>{m.sets.map((set) => setPoints(m, set, me.id).join('–')).join(', ')}</span>
                <span>{countdown(m.confirm_deadline, T)}</span>
              </div>
              <div className="need-actions">
                <button className="btn btn-s btn-ink" disabled={busy} onClick={() => act(`/matches/${m.id}/confirm`, 'POST', 'toast_confirmed')}>{T('btn_confirm')}</button>
                <button className="btn btn-s btn-line" disabled={busy} onClick={() => act(`/matches/${m.id}/dispute`, 'POST', 'toast_disputed')}>{T('btn_dispute')}</button>
              </div>
            </div>;
          })}
        </div>}

        {tickets.length > 0 ? <div className="tickets">
          {tickets.map(({ round, ps }) => <Ticket key={round.id} round={round} ps={ps} me={me} standing={standing} scoreOf={scoreOf} lastMeeting={lastMeeting} log={log(round)} T={T} lang={lang} />)}
        </div> : <div className="blank"><Ball /><p>{T(playing.length || signup ? 'mine_empty' : 'league_no_rounds')}</p></div>}

        {signup && signup.signed_up && <div className="signed">
          <Ic name="check" size={18} />
          <p><b>{T('signed_line', { n: pad(signup.number) })}</b> {T('round_signup_count', { n: signup.signup_count })} {tidy(T('signed_draw', { date: formatDay(signup.signup_deadline, lang) }))}</p>
          <button type="button" className="link" disabled={busy} onClick={toggleSignup}>{T('btn_round_leave')}</button>
        </div>}
      </div>

      <aside className="rail">
        {/* The open round: the one coloured block on the page until I'm in, one quiet line after. */}
        {joinable && <div className="signup">
          <h2 className="sub-title">{T('signup_title', { n: pad(signup.number) })}</h2>
          <p className="signup-sub">{tidy(T(`round_signup_sub${signup.format === 'draw' ? '' : `_${signup.format}`}`, { signup: formatDay(signup.signup_deadline, lang), play: formatDay(signup.play_deadline, lang) }))}</p>
          <div className="crowd">{Array.from({ length: Math.min(signup.signup_count, 24) }, (_, i) => <i key={i} />)}<i className="open" /></div>
          <p className="crowd-note">{T('round_signup_count', { n: signup.signup_count })} {T('signup_you_missing')}</p>
          {/* a phone gets the same card as one strip at the top of the page: who is in, until when, one button */}
          <p className="signup-short touch-only">{T('signup_short', { n: signup.signup_count, left: left(signup.signup_deadline, lang, T) })}</p>
          <button className="btn btn-ink" disabled={busy} onClick={toggleSignup}><span className="desk-only">{T('btn_round_join')}</span><span className="touch-only">{T('btn_round_join_short')}</span></button>
        </div>}
        <Position me={me} standings={standings} matches={matches} T={T} lang={lang} />
      </aside>
    </div>

    {(playing.length > 0 || past.length > 0) && <div>
      <h2 className="head">{T('sec_rounds')}</h2>
      <div className="rounds">
        {playing.map(section)}
        {past.length > 0 && <details className="past"><summary><h3 className="past-title">{T('past_rounds_title')}</h3><span className="past-n">{past.length}</span><Ic name="chevron" size={18} /></summary>{past.map(section)}</details>}
      </div>
    </div>}
  </section>;
}

// A round's slip: the band on top says which round and until when, every row is one opponent.
// Until a match is played the thing to do is arrange it, so the filled button is the quickest way
// to reach the opponent and "log result" is the quiet one.
function Ticket({ round, ps, me, standing, scoreOf, lastMeeting, log, T, lang }) {
  const rating = (id) => standing.get(id)?.rating;
  const group = round.format === 'groups' && ps[0].group;
  return <article className={`ticket${soon(dueOf(round)) ? ' ticket-urgent' : ''}`}>
    <header className="ticket-stub">
      <span className="stub-word">{T('round_word')}</span><b className="stub-no d">{pad(round.number)}</b>
      <span className="stub-format">{group ? T('group_title', { name: group }) : T(`format_tag_${round.format}`)}</span>
      <span className="stub-due"><span>{T('until', { date: formatDay(dueOf(round), lang) })}</span><b>{left(dueOf(round), lang, T)}</b></span>
    </header>
    <ul className="ticket-rows">{ps.map((p) => {
      if (p.status === 'bye') return <li key={p.id} className="tm tm-bye">{T('knockout_bye')}</li>;
      const meIsA = p.player_a_id === me.id;
      const oppId = meIsA ? p.player_b_id : p.player_a_id, oppName = meIsA ? p.player_b_name : p.player_a_name;
      const contact = p.opponent_contact, phone = contact?.phone?.trim(), score = scoreOf(p, me.id), met = lastMeeting(oppId);
      const gap = rating(oppId) != null && rating(me.id) != null ? Math.round(rating(oppId) - rating(me.id)) : null;
      // A number with a country code can be opened straight in WhatsApp; any other goes to SMS.
      const whatsapp = phone && phone.startsWith('+');
      return <li key={p.id} className="tm">
        <div className="tm-who">
          <p className="tm-name"><b>{oppName}</b>{rating(oppId) != null && <span>{Math.round(rating(oppId))}</span>}</p>
          <span>{gap != null && <>{T(gap > 0 ? 'gap_above' : gap < 0 ? 'gap_below' : 'gap_same', { n: Math.abs(gap) })}, </>}{met ? T(met[0] > met[1] ? 'h2h_won' : 'h2h_lost', { score: `${met[0]}:${met[1]}` }) : T('h2h_none')}</span>
        </div>
        {p.status === 'reported' ? <p className="tm-wait">{score && <b className="d">{score[0]}:{score[1]}</b>}<span>{T('ticket_waiting', { name: firstName(oppName) })}</span></p>
          : <div className="tm-acts">
            {/* arranging the match comes first, so the quickest way to reach the opponent is the filled button */}
            {contact && <a className="btn btn-s btn-ink" href={phone ? (whatsapp ? `https://wa.me/${phone.replace(/\D/g, '')}` : `sms:${phone}`) : `mailto:${contact.email}`}>{phone ? (whatsapp ? 'WhatsApp' : 'SMS') : T('btn_email')}</a>}
            {/* a phone can dial and open mail, so there the other ways are words to tap; a desktop shows the number and address themselves */}
            {phone && <a className="link" href={`tel:${phone}`}><span className="touch-only">{T('btn_call')}</span><span className="desk-only">{phone}</span></a>}
            {contact && <a className={`link${phone ? '' : ' desk-only'}`} href={`mailto:${contact.email}`}><span className="touch-only">{T('btn_email')}</span><span className="desk-only">{contact.email}</span></a>}
            <button className="btn btn-s btn-line tm-log" onClick={() => log(p, oppName)}><span className="desk-only">{T('btn_log_match')}</span><span className="touch-only">{T('btn_log_short')}</span></button>
          </div>}
      </li>;
    })}</ul>
  </article>;
}

// One round, folded to a line: number, format, how far it is, until when. Opened, it shows the
// bracket, the group tables or the list of pairs.
function RoundSection({ round, me, scoreOf, log, T, lang }) {
  const playing = round.status === 'playing';
  const mine = round.pairings.filter((p) => isMine(p, me.id));
  const inCurrentStage = mine.some((p) => p.stage === round.stage);
  const note = !round.pairings.length ? null
    : round.format === 'knockout' ? (playing && !inCurrentStage ? T(round.signed_up ? 'knockout_eliminated' : 'round_not_playing') : null)
    : mine.length ? null : T(round.signed_up ? 'round_bye' : 'round_not_playing');
  return <details className={`round round-${round.status}`}>
    <summary>
      <h3 className="round-title d">{T('round_word')} {pad(round.number)}</h3>
      <span className="round-format">{T(`format_tag_${round.format}`)}</span>
      <Progress round={round} T={T} />
      <span className="round-due">{playing ? T('until', { date: formatDay(dueOf(round), lang) }) : T('round_finished_sub', { play: formatDay(round.play_deadline, lang) })}</span>
      <Ic name="chevron" size={18} />
    </summary>
    <div className="round-body">
      {note && <p className="round-note">{note}</p>}
      {!round.pairings.length ? <Empty>{T('round_no_pairings')}</Empty>
        : round.format === 'knockout' ? <Bracket round={round} me={me} scoreOf={scoreOf} T={T} />
        : round.format === 'groups' ? <>
          <p className="legend"><span><i className="xt-w" />{T('legend_won')}</span><span><i className="xt-l" />{T('legend_lost')}</span><span><i className="xt-wait" />{T('pairing_status_reported')}</span></p>
          <div className="groups">{round.groups.map((group) =>
            <CrossTable key={group.name} group={group} pairings={round.pairings.filter((p) => p.group === group.name)} me={me} scoreOf={scoreOf} log={playing ? log : null} T={T} />)}</div>
        </>
        : <ul className="fxs">{round.pairings.map((p) => <Fixture key={p.id} p={p} me={me} score={scoreOf(p)} T={T} />)}</ul>}
    </div>
  </details>;
}

// One pairing of a draw round: name – score – name. Until there is a result the middle says why.
function Fixture({ p, me, score, T }) {
  const side = (s) => {
    const id = p[`player_${s}_id`], name = p[`player_${s}_name`];
    return <span className={`fx-p fx-${s}${p.winner_id && p.winner_id === id ? ' won' : ''}`}><span>{name || '—'}</span>{id === me.id && <You T={T} />}</span>;
  };
  return <li className={`fx fx-${p.status}`}>
    {side('a')}
    <span className="fx-mid">{score ? <><b className="d">{score[0]}</b><i>:</i><b className="d">{score[1]}</b></> : p.status === 'open' ? 'vs' : T(`pairing_status_${p.status}`)}</span>
    {side('b')}
  </li>;
}

// A group as a cross table: every row is a player, every column an opponent, the cell is the
// result from the row player's side. It replaces both the group table and the list of matches.
// A match that is still to play is an empty box; the ones in my own row open the result sheet.
function CrossTable({ group, pairings, me, scoreOf, log, T }) {
  const players = group.standings;
  const between = (x, y) => pairings.find((p) => (p.player_a_id === x && p.player_b_id === y) || (p.player_a_id === y && p.player_b_id === x));
  const cell = (row, col) => {
    if (row.user_id === col.user_id) return <td key={col.user_id} className="xt-self" />;
    const p = between(row.user_id, col.user_id), score = p && scoreOf(p, row.user_id);
    if (!p || !score) {
      const mineToPlay = log && p && p.status === 'open' && row.user_id === me.id;
      return <td key={col.user_id} className={`xt-${p ? p.status : 'open'}`} title={p ? T(`pairing_status_${p.status}`) : ''}>
        {mineToPlay ? <button type="button" onClick={() => log(p, col.name)} aria-label={T('log_vs', { name: col.name })}>+</button> : p && p.status === 'unplayed' ? '×' : ''}
      </td>;
    }
    const state = p.status === 'played' ? (score[0] > score[1] ? 'w' : 'l') : 'wait';
    return <td key={col.user_id} className={`xt-${state}`} title={T(`pairing_status_${p.status}`)}>{score[0]}:{score[1]}</td>;
  };
  return <div className="xt-wrap"><table className="xt">
    <thead><tr>
      <th className="xt-title">{T('group_title', { name: group.name })}</th>
      {players.map((col) => <th key={col.user_id} title={col.name} className={col.user_id === me.id ? 'is-me' : ''}>{code(col.name)}</th>)}
      <th className="xt-n">{T('col_won')}</th><th className="xt-n">{T('col_lost')}</th>
    </tr></thead>
    <tbody>{players.map((row, i) => <tr key={row.user_id}>
      <th scope="row"><span className="xt-rank">{i + 1}</span><span className="xt-name">{row.name}</span>{row.user_id === me.id && <You T={T} />}</th>
      {players.map((col) => cell(row, col))}
      <td className="xt-n">{row.won}</td><td className="xt-n">{row.lost}</td>
    </tr>)}</tbody>
  </table>
</div>;
}

// Knockout bracket. Stage 1 has a pairing in every slot and each later stage has half as many
// slots; stages the backend hasn't created yet are drawn as empty boxes so the shape is complete.
// A phone shows one stage at a time, picked with the tabs above; it opens on the one being played.
function Bracket({ round, me, scoreOf, T }) {
  const firstStage = round.pairings.filter((p) => p.stage === 1);
  const slots = Math.max(...firstStage.map((p) => p.slot)) + 1;
  const stages = Math.round(Math.log2(slots)) + 1;
  const [shown, setShown] = useState(Math.min(round.stage || stages, stages));
  const at = (stage, slot) => round.pairings.find((p) => p.stage === stage && p.slot === slot);
  const title = (stage) => T({ 1: 'bracket_final', 2: 'bracket_semifinal', 4: 'bracket_quarterfinal' }[slots >> (stage - 1)] || 'bracket_round', { n: stage });
  // Who goes through from a pairing, once that is settled: the winner, or whoever had the bye.
  const through = (p) => (!p ? null : p.status === 'bye' || (p.status === 'played' && p.winner_id === p.player_a_id) ? { id: p.player_a_id, name: p.player_a_name }
    : p.status === 'played' && p.winner_id ? { id: p.player_b_id, name: p.player_b_name } : null);
  const champion = through(at(stages, 0));
  const player = (p, s, score) => {
    const id = p[`player_${s}_id`], name = p[`player_${s}_name`];
    if (!id) return <div className="bm-row bm-none">{T('pairing_status_bye')}</div>;
    const won = p.status === 'bye' || (p.winner_id && p.winner_id === id);
    return <div className={`bm-row${won ? ' won' : ''}${p.winner_id && !won ? ' lost' : ''}`}>
      <span>{name}</span>{id === me.id && <You T={T} />}<b className="d">{score ? score[s === 'a' ? 0 : 1] : ''}</b>
    </div>;
  };
  // A box of a stage that isn't drawn yet already says who it is waiting for: slot k is fed by
  // slots 2k and 2k + 1 of the stage before. Whoever has made it is named; a match still being
  // played is shown as its two surnames.
  const waiting = (stage, slot) => <div className="bm bm-tbd">{[0, 1].map((half) => {
    const feeder = at(stage - 1, 2 * slot + half), who = through(feeder);
    return <div key={half} className="bm-row">{who ? <><span>{who.name}</span>{who.id === me.id && <You T={T} />}</>
      : feeder && feeder.player_b_id && feeder.status !== 'unplayed' && <span className="bm-either">{surname(feeder.player_a_name)} / {surname(feeder.player_b_name)}</span>}</div>;
  })}</div>;
  const all = Array.from({ length: stages }, (_, index) => index + 1);
  return <div className="bk-wrap">
    <div className="seg bk-tabs touch-only">{all.map((stage) =>
      <button key={stage} type="button" className={stage === shown ? 'on' : ''} onClick={() => setShown(stage)}>{title(stage)}</button>)}</div>
    <div className="bk">
      {all.map((stage) => <div key={stage} className={`bk-col${round.stage === stage && round.status === 'playing' ? ' bk-now' : ''}${stage === shown ? ' bk-shown' : ''}`}>
        <h4 className="bk-title">{title(stage)}</h4>
        <div className="bk-slots">{Array.from({ length: slots >> (stage - 1) }, (_, slot) => {
          const p = at(stage, slot), score = p && scoreOf(p);
          // No pairing in a stage that already exists means both feeder matches went unplayed.
          return <div key={slot} className="bk-slot">{p
            ? <div className={`bm bm-${p.status}${isMine(p, me.id) && (p.status === 'open' || p.status === 'reported') ? ' is-me' : ''}`}>{player(p, 'a', score)}{player(p, 'b', score)}</div>
            : round.stage && stage <= round.stage ? <div className="bm bm-dead" /> : waiting(stage, slot)}</div>;
        })}</div>
      </div>)}
      {champion && <div className={`bk-col bk-end${shown === stages ? ' bk-shown' : ''}`}>
        <h4 className="bk-title">{T('champion_label')}</h4>
        <div className="bk-slots"><div className="bk-slot"><div className="champ">{champion.name}</div></div></div>
      </div>}
    </div>
  </div>;
}

// ---------------------------------------------------------------- standings

function Standings({ session, request, T, lang, fail }) {
  const { me, venue } = session;
  const [sport, setSport] = useState(venue.enabled_sports[0]);
  const [data, setData] = useState(null);
  useEffect(() => {
    Promise.all([request(`/league/standings?sport=${sport}`), request(`/matches?sport=${sport}`)])
      .then(([rows, matches]) => setData({ rows, matches })).catch(fail);
  }, [request, sport, fail]);
  const rows = data ? data.rows : [], matches = data ? data.matches : [];
  // Where everyone stood a week ago: a player's rating then is the one they brought into their
  // first counted match since (matches come newest first, so the oldest one in the window wins).
  // ponytail: uses when a match was reported, not when it was confirmed; a day off at the edge.
  const weekAgo = Date.now() - 7 * 86400000, then = new Map();
  for (const m of matches) {
    if (!counts(m) || m.rating_winner_before == null || new Date(m.created_at).getTime() < weekAgo) continue;
    then.set(m.winner_id, m.rating_winner_before);
    then.set(m.winner_id === m.reporter_id ? m.opponent_id : m.reporter_id, m.rating_loser_before);
  }
  const before = rows.map((r) => ({ id: r.user_id, rating: then.get(r.user_id) ?? r.rating })).sort((a, b) => b.rating - a.rating);
  const oldRank = new Map(before.map((r, i) => [r.id, i + 1]));
  // Wins in a row up to now, counted back from each player's latest match.
  // ponytail: walks the whole match list once per player; fine for a club, index it if it grows.
  const runOf = (id) => { let n = 0; for (const m of matches) { if (!counts(m) || !involves(m, id)) continue; if (m.winner_id !== id) break; n++; } return n; };
  const runs = new Map(rows.map((r) => [r.user_id, runOf(r.user_id)]));
  const gains = rows.map((r) => ({ ...r, gain: Math.round(r.rating - (then.get(r.user_id) ?? r.rating)) })).filter((r) => r.gain > 0).sort((a, b) => b.gain - a.gain).slice(0, 3);
  const longest = rows.reduce((top, r) => (runs.get(r.user_id) > (top ? runs.get(top.user_id) : 1) ? r : top), null);
  const who = (r) => <><span>{r.name}</span>{r.user_id === me.id && <You T={T} />}</>;
  const mine = rows.find((r) => r.user_id === me.id);
  const myMove = mine && then.size ? oldRank.get(me.id) - mine.rank : 0;
  return <section className="page">
    <header className="lead lead-row">
      <div><h1 className="title">{mine ? T('stand_title', { rank: mine.rank, n: rows.length }) : T('standings_title')}</h1>
        {myMove !== 0 && <p className="lead-sub">{T(myMove > 0 ? 'stand_up' : 'stand_down', { n: Math.abs(myMove) })}</p>}</div>
      {venue.enabled_sports.length > 1 && <SportTabs sports={venue.enabled_sports} selected={sport} onSelect={setSport} T={T} />}
    </header>
    {!data ? <Loading /> : !rows.length ? <Empty>{T('empty_standings')}</Empty> : <div className="cols">
      <div className="main">
        <p className="legend lt-legend"><span><span className="streak"><i className="w" /></span>{T('legend_won')}</span><span><span className="streak"><i className="l" /></span>{T('legend_lost')}</span><span>{T('me_form')}: {T('form_order')}</span></p>
        <table className="lt">
          <thead><tr><th className="lt-rank">#</th><th>{T('col_player')}</th><th className="lt-form">{T('me_form')}</th><th className="lt-n lt-rec">{T('me_record')}</th><th className="lt-n lt-rating">{T('me_rating')}</th></tr></thead>
          <tbody>{rows.map((r) => {
            const move = then.size ? oldRank.get(r.user_id) - r.rank : 0;
            return <tr key={r.user_id} className={r.user_id === me.id ? 'is-me' : ''}>
              <td className="lt-rank"><b className="d">{r.rank}</b>{move !== 0 && <span className={`move ${move > 0 ? 'up' : 'down'}`}>{move > 0 ? '▲' : '▼'}{Math.abs(move)}</span>}</td>
              <td className="lt-name"><div>{who(r)}</div><small>{r.won}–{r.lost}</small></td>
              <td className="lt-form"><Form results={formOf(matches, r.user_id)} /></td>
              <td className="lt-n lt-rec">{r.won}–{r.lost}</td>
              <td className="lt-n lt-rating d">{Math.round(r.rating)}</td>
            </tr>;
          })}</tbody>
        </table>
      </div>
      <aside className="rail">
        <div>
          <h2 className="head">{T('week_title')}</h2>
          {gains.length ? <><h3 className="fact-title">{T('week_gain')}</h3>
            <ol className="fact-rows">{gains.map((r) => <li key={r.user_id}>{who(r)}<span className="delta up">{signed(r.gain)}</span></li>)}</ol></>
            : <p className="rail-note">{T('week_none')}</p>}
          {longest && <><h3 className="fact-title">{T('week_streak')}</h3>
            <ol className="fact-rows"><li>{who(longest)}<b>{plural(T, lang, 'streak', runs.get(longest.user_id))}</b></li></ol></>}
        </div>
      </aside>
    </div>}
  </section>;
}

// ---------------------------------------------------------------- results

// "today", "yesterday", then the date written out.
function dayLabel(iso, lang) {
  const midnight = (d) => new Date(d).setHours(0, 0, 0, 0);
  const days = Math.round((midnight(Date.now()) - midnight(iso)) / 86400000);
  const label = days <= 1 ? new Intl.RelativeTimeFormat(locale(lang), { numeric: 'auto' }).format(-days, 'day')
    : new Date(iso).toLocaleDateString(locale(lang), { weekday: 'long', day: 'numeric', month: 'long' });
  return label[0].toUpperCase() + label.slice(1);
}
// A win over somebody rated this much higher gets a line under the score.
const UPSET_GAP = 40;

function History({ session, request, T, lang, fail, notify }) {
  const { me, venue } = session;
  const [sport, setSport] = useState('');
  const [onlyMine, setOnlyMine] = useState(false);
  const [matches, setMatches] = useState(null);
  const [voiding, setVoiding] = useState(null);
  const load = useCallback(() => request(`/matches${sport ? `?sport=${sport}` : ''}`).then(setMatches).catch(fail), [request, sport, fail]);
  useEffect(() => { load(); }, [load]);
  const voidMatch = async (id) => {
    try {
      await request(`/matches/${id}/void`, { method: 'POST' });
      notify(T('toast_match_voided')); setVoiding(null); await load();
    } catch (error) { fail(error); }
  };
  const names = new Map(session.users.map((u) => [u.id, u.name]));
  const shown = (matches || []).filter((m) => !onlyMine || involves(m, me.id));
  // Matches arrive newest first; cut the list into days.
  const days = [];
  for (const m of shown) {
    const key = new Date(m.created_at).toDateString();
    if (!days.length || days[days.length - 1].key !== key) days.push({ key, items: [] });
    days[days.length - 1].items.push(m);
  }
  const board = (m) => {
    const loserId = m.winner_id === m.reporter_id ? m.opponent_id : m.reporter_id;
    const settled = m.rating_winner_after != null;
    const gap = m.rating_winner_before != null ? Math.round(m.rating_loser_before - m.rating_winner_before) : 0;
    const row = (id, won) => <tr className={won ? 'won' : ''}>
      <th scope="row"><span>{names.get(id) || `#${id}`}</span>{id === me.id && <You T={T} />}</th>
      {/* always five set columns, so scores line up from one match to the next */}
      {Array.from({ length: 5 }, (_, i) => { const set = m.sets[i], [own, other] = set ? setPoints(m, set, id) : []; return <td key={i} className={set ? (own > other ? 'set-w' : '') : 'set-none'}>{set ? own : ''}</td>; })}
      <td className="board-sets d">{setTally(m, id)[0]}</td>
      <td className="board-delta">{settled && <span className={`delta ${won ? 'up' : 'down'}`}>{signed(Math.round(won ? m.rating_winner_after - m.rating_winner_before : m.rating_loser_after - m.rating_loser_before))}</span>}</td>
    </tr>;
    return <li key={m.id} className={`res res-${m.status}`}>
      <table className="board"><tbody>{row(m.winner_id, true)}{row(loserId, false)}</tbody></table>
      {!counts(m) && <p className={`res-note res-note-${m.status}`}>{T(`status_${m.status}`)}</p>}
      {counts(m) && gap >= UPSET_GAP && <p className="res-note"><b>{T('tag_upset')}</b> {T('tag_upset_sub', { n: gap })}</p>}
      {me.role === 'admin' && m.status !== 'voided' && (voiding === m.id ? <div className="ask"><p>{T('confirm_void_match')}</p>
        <button type="button" className="btn btn-s btn-ink" onClick={() => voidMatch(m.id)}>{T('btn_void_match')}</button>
        <button type="button" className="btn btn-s btn-line" onClick={() => setVoiding(null)}>{T('btn_keep')}</button>
      </div> : <p className="res-note"><button type="button" className="link res-void" onClick={() => setVoiding(m.id)}>{T('btn_void_match')}</button></p>)}
    </li>;
  };
  return <section className="page">
    <header className="lead lead-row">
      <h1 className="title">{T('history_title')}</h1>
      <div className="filters">
        <div className="seg" role="group">
          <button type="button" className={!onlyMine ? 'on' : ''} onClick={() => setOnlyMine(false)}>{T('history_all')}</button>
          <button type="button" className={onlyMine ? 'on' : ''} onClick={() => setOnlyMine(true)}>{T('history_mine')}</button>
        </div>
        {venue.enabled_sports.length > 1 && <SportTabs sports={venue.enabled_sports} selected={sport} onSelect={setSport} all T={T} />}
      </div>
    </header>
    {!matches ? <Loading /> : !shown.length ? <Empty>{T('empty_history')}</Empty> : <div>{days.map((day) => <section key={day.key} className="day">
      <h2 className="day-title">{dayLabel(day.items[0].created_at, lang)}</h2>
      <ul className="results">{day.items.map(board)}</ul>
    </section>)}</div>}
  </section>;
}

// ---------------------------------------------------------------- club admin

// Tiny diagrams of the three round formats for the picker.
const FORMAT_ART = {
  draw: '<circle cx="8" cy="10" r="4"/><circle cx="40" cy="10" r="4"/><path d="M13 10h22"/><circle cx="8" cy="26" r="4"/><circle cx="40" cy="26" r="4"/><path d="M13 26h22"/>',
  groups: '<rect x="4" y="4" width="18" height="12" rx="3"/><rect x="26" y="4" width="18" height="12" rx="3"/><rect x="4" y="20" width="18" height="12" rx="3"/><rect x="26" y="20" width="18" height="12" rx="3"/>',
  knockout: '<path d="M4 6h10v8H4M4 22h10v8H4M14 10h8v16h-8M22 18h10"/><circle cx="38" cy="18" r="5"/>',
};
// A date n days from today, in the form a date input takes.
const dateInput = (when) => { const d = new Date(when); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const inDays = (n) => dateInput(Date.now() + n * 86400000);

function Settings({ session, request, T, lang, fail, notify, updateVenue }) {
  const { venue } = session;
  const [busy, setBusy] = useState(false);
  const [roundError, setRoundError] = useState('');
  const [sport, setSport] = useState(venue.enabled_sports[0]);
  const [format, setFormat] = useState('draw');
  const [bestOf, setBestOf] = useState(5);
  // The sport's rounds (undefined while loading). A sport has one round taking signups at a time,
  // so while there is one the page shows it instead of the form for opening the next.
  const [rounds, setRounds] = useState(undefined);
  const [asking, setAsking] = useState(false);
  // What the admin is in the middle of: { type: 'dates' | 'move' | 'remove' | 'password', id, ... }.
  const [doing, setDoing] = useState(null);
  const [players, setPlayers] = useState(null);
  const loadPlayers = useCallback(() => request('/admin/players').then(setPlayers).catch(fail), [request, fail]);
  useEffect(() => { loadPlayers(); }, [loadPlayers]);
  const loadOpen = useCallback(() => request(`/league/rounds?sport=${sport}`).then(setRounds).catch(fail), [request, sport, fail]);
  useEffect(() => { setRounds(undefined); setAsking(false); loadOpen(); }, [loadOpen]);
  const open = rounds && rounds.find((r) => r.status === 'signup');
  const playing = (rounds || []).filter((r) => r.status === 'playing').sort((a, b) => a.number - b.number);
  const drawNow = async () => {
    setBusy(true);
    try {
      await request(`/league/rounds/${open.id}/draw`, { method: 'POST' });
      notify(T('toast_round_drawn')); setAsking(false); await loadOpen();
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const toggleSport = async (value) => {
    const next = venue.enabled_sports.includes(value) ? venue.enabled_sports.filter((item) => item !== value) : [...venue.enabled_sports, value];
    if (!next.length) { notify(T('error_need_one_sport'), 'error'); return; }
    setBusy(true);
    try {
      updateVenue(await request('/venue/sports', { method: 'PATCH', body: { enabled_sports: next } }));
      notify(T('toast_sports_updated'));
      if (!next.includes(sport)) setSport(next[0]);
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  // A date input has no time; a deadline means "until the end of that day" in the admin's timezone.
  const endOfDay = (date) => new Date(`${date}T23:59:59`).toISOString();
  const openRound = async (event) => {
    event.preventDefault(); setBusy(true); setRoundError('');
    const values = formValues(event);
    try {
      await request('/league/rounds', { method: 'POST', body: {
        sport, signup_deadline: endOfDay(values.signup_deadline), play_deadline: endOfDay(values.play_deadline), format_sets: bestOf,
        format, ...(format === 'groups' ? { group_size: Number(values.group_size) } : {}),
      } });
      notify(T('toast_round_opened')); await loadOpen();
    } catch (error) { setRoundError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  // One wrapper for the admin's small actions: run it, say so, reload what it changed.
  const act = async (run, toast, then = loadOpen) => {
    setBusy(true);
    try { const result = await run(); if (toast) notify(T(toast)); setDoing(null); await then(); return result; }
    catch (error) { fail(error); } finally { setBusy(false); }
  };
  const moveDeadlines = (event, round) => {
    event.preventDefault();
    const values = formValues(event);
    act(() => request(`/league/rounds/${round.id}`, { method: 'PATCH', body: {
      ...(values.signup_deadline ? { signup_deadline: endOfDay(values.signup_deadline) } : {}), play_deadline: endOfDay(values.play_deadline),
    } }), 'toast_deadlines_moved');
  };
  const newPassword = async (player) => {
    const result = await act(() => request(`/users/${player.id}/temporary-password`, { method: 'POST' }), null, async () => {});
    if (result) setDoing({ type: 'password', id: player.id, password: result.password });
  };
  const inviteLink = `${typeof window === 'undefined' ? '' : window.location.origin}/auth/players?code=${venue.invite_code}`;
  const place = [venue.address, venue.latitude != null && venue.longitude != null ? `${venue.latitude.toFixed(4)}, ${venue.longitude.toFixed(4)}` : null].filter(Boolean).join(', ');
  return <section className="page">
    <header className="lead lead-row">
      <div><h1 className="title">{T('nav_settings')}</h1>{place && <p className="lead-sub">{place}</p>}</div>
      {venue.enabled_sports.length > 1 && <SportTabs sports={venue.enabled_sports} selected={sport} onSelect={setSport} T={T} />}
    </header>
    <div className="cols">
      <div className="main">{!rounds ? <Loading /> : <>{open ? <div className="now">
        <h2 className="sub-title">{T('signup_title', { n: pad(open.number) })}</h2>
        <dl className="now-facts">
          <div><dt>{T('admin_fact_signed')}</dt><dd>{open.signup_count}</dd></div>
          <div><dt>{T('label_round_format')}</dt><dd>{T(`format_tag_${open.format}`)}</dd></div>
          <div><dt>{T('admin_fact_close')}</dt><dd>{formatDay(open.signup_deadline, lang)}</dd></div>
          <div><dt>{T('admin_fact_play')}</dt><dd>{formatDay(open.play_deadline, lang)}</dd></div>
        </dl>
        {open.signups.length > 0 && <ul className="chips" aria-label={T('admin_fact_signed')}>{open.signups.map((player) => <li key={player.id}>{player.name}
          <button type="button" disabled={busy} aria-label={T('remove_signup_label', { name: player.name })} onClick={() => act(() => request(`/league/rounds/${open.id}/signups/${player.id}`, { method: 'DELETE' }), 'toast_signup_removed')}><Ic name="x" size={14} /></button>
        </li>)}</ul>}
        <p className="hint">{tidy(T('admin_signup_sub', { date: formatDay(open.signup_deadline, lang) }))} {T('admin_next_note')}</p>
        {doing?.type === 'dates' && <form className="form-row dates" onSubmit={(e) => moveDeadlines(e, open)}>
          <label><span>{T('label_signup_deadline')}</span><input type="date" name="signup_deadline" required defaultValue={dateInput(open.signup_deadline)} min={inDays(0)} /></label>
          <label><span>{T('label_play_deadline')}</span><input type="date" name="play_deadline" required defaultValue={dateInput(open.play_deadline)} min={inDays(1)} /></label>
          <div className="dates-acts"><button className="btn btn-s btn-ink" type="submit" disabled={busy}>{T('btn_save')}</button><button type="button" className="btn btn-s btn-line" onClick={() => setDoing(null)}>{T('btn_cancel')}</button></div>
        </form>}
        {/* closing signup early can't be taken back, so the button asks once more in place */}
        {asking ? <div className="ask"><p>{T('confirm_draw_now')}</p>
          <button type="button" className="btn btn-s btn-ink" disabled={busy} onClick={drawNow}>{T('btn_draw_yes')}</button>
          <button type="button" className="btn btn-s btn-line" disabled={busy} onClick={() => setAsking(false)}>{T('btn_cancel')}</button>
        </div> : <div className="now-acts"><button type="button" className="btn btn-line" onClick={() => setAsking(true)}>{T('btn_draw_now')}</button>
          {doing?.type !== 'dates' && <button type="button" className="link" onClick={() => setDoing({ type: 'dates' })}>{T('btn_move_deadlines')}</button>}</div>}
      </div> : <form className="form" onSubmit={openRound}>
        <h2 className="sub-title">{T('settings_round_title')}</h2>
        <div className="field"><span>{T('label_round_format')}</span>
          <div className="opts">{['draw', 'groups', 'knockout'].map((item) => <button key={item} type="button" className={`opt${format === item ? ' on' : ''}`} aria-pressed={format === item} onClick={() => setFormat(item)}>
            <svg viewBox="0 0 48 36" fill="none" stroke="currentColor" strokeWidth="2.200" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" dangerouslySetInnerHTML={{ __html: FORMAT_ART[item] }} />
            <b>{T(`format_tag_${item}`)}</b>
          </button>)}</div>
          <small>{T(`format_${format}_hint`)}</small></div>
        <div className="form-row">
          <label><span>{T('label_signup_deadline')}</span><input type="date" name="signup_deadline" required defaultValue={inDays(7)} min={inDays(0)} /></label>
          <label><span>{T('label_play_deadline')}</span><input type="date" name="play_deadline" required defaultValue={inDays(28)} min={inDays(1)} /></label>
        </div>
        <div className="form-row">
          <div className="field"><span>{T('label_format_sets')}</span>
            <div className="seg">{[3, 5].map((n) => <button key={n} type="button" className={bestOf === n ? 'on' : ''} aria-pressed={bestOf === n} onClick={() => setBestOf(n)}>{T(`best_of_${n}`)}</button>)}</div></div>
          {format === 'groups' && <label><span>{T('label_group_size')}</span><input type="number" name="group_size" min="3" max="8" defaultValue="4" required /></label>}
        </div>
        {roundError && <p className="form-error">{roundError}</p>}
        <div><button className="btn btn-ink" type="submit" disabled={busy}>{T('btn_open_round')}</button></div>
      </form>}
      {playing.length > 0 && <div className="in-play">
        <h2 className="head">{T('admin_playing')}</h2>
        <ul className="rows">{playing.map((round) => <li key={round.id}>
          <b className="round-title d">{T('round_word')} {pad(round.number)}</b><span className="round-format">{T(`format_tag_${round.format}`)}</span>
          {doing?.type === 'move' && doing.id === round.id ? <form className="move" onSubmit={(e) => moveDeadlines(e, round)}>
            <input type="date" name="play_deadline" required aria-label={T('label_play_deadline')} defaultValue={dateInput(round.play_deadline)} min={inDays(1)} />
            <button className="btn btn-s btn-ink" type="submit" disabled={busy}>{T('btn_save')}</button><button type="button" className="btn btn-s btn-line" onClick={() => setDoing(null)}>{T('btn_cancel')}</button>
          </form> : <><Progress round={round} T={T} /><span className="round-due">{T('until', { date: formatDay(dueOf(round), lang) })}</span>
            <button type="button" className="link" onClick={() => setDoing({ type: 'move', id: round.id })}>{T('btn_move_deadline')}</button></>}
        </li>)}</ul>
      </div>}
      <div className="in-play">
        <h2 className="head">{T('admin_players_title')}{players && <span className="head-n">{players.length}</span>}</h2>
        {!players ? <Loading /> : <ul className="rows people">{players.map((player) => <li key={player.id}>
          <p className="person"><b>{player.name}</b>{player.id === session.me.id ? <You T={T} /> : null}<span>{player.email}{player.phone ? `, ${player.phone}` : ''}</span></p>
          {player.id !== session.me.id && !(doing?.id === player.id && doing.type !== 'move') && <span className="person-acts">
            <button type="button" className="link" disabled={busy} onClick={() => newPassword(player)}>{T('btn_temp_password')}</button>
            <button type="button" className="link" onClick={() => setDoing({ type: 'remove', id: player.id })}>{T('btn_remove_player')}</button>
          </span>}
          {doing?.type === 'remove' && doing.id === player.id && <div className="ask"><p>{T('confirm_remove_player', { name: player.name })}</p>
            <button type="button" className="btn btn-s btn-ink" disabled={busy} onClick={() => act(() => request(`/users/${player.id}`, { method: 'DELETE' }), 'toast_player_removed', () => Promise.all([loadPlayers(), loadOpen()]))}>{T('btn_remove_player')}</button>
            <button type="button" className="btn btn-s btn-line" onClick={() => setDoing(null)}>{T('btn_cancel')}</button>
          </div>}
          {doing?.type === 'password' && doing.id === player.id && <div className="ask"><p>{T('temp_password_note', { name: firstName(player.name) })}</p>
            <code className="secret">{doing.password}</code>
            <button type="button" className="btn btn-s btn-line" onClick={() => setDoing(null)}>{T('btn_done')}</button>
          </div>}
        </li>)}</ul>}
      </div></>}</div>
      <aside className="rail"><div>
        <h2 className="head">{T('admin_invite_title')}</h2>
        <p className="invite d">{venue.invite_code}</p>
        <p className="rail-note">{T('admin_invite_hint')}</p>
        <p className="invite-acts">
          <button type="button" className="btn btn-s btn-ink" onClick={() => navigator.clipboard.writeText(inviteLink).then(() => notify(T('toast_invite_copied')), () => notify(inviteLink))}>{T('btn_copy_invite')}</button>
          <button type="button" className="link" disabled={busy} onClick={() => act(async () => updateVenue(await request('/venue/invite-code', { method: 'POST' })), 'toast_code_renewed', async () => {})}>{T('btn_new_code')}</button>
        </p>
      </div><div>
        <h2 className="head">{T('settings_sports_title')}</h2>
        <ul className="switches">{SPORTS.map((item) => <li key={item}>
          <span>{T(`sport_${item}`)}</span>
          <button type="button" className={`switch${venue.enabled_sports.includes(item) ? ' on' : ''}`} aria-label={T(`sport_${item}`)} aria-pressed={venue.enabled_sports.includes(item)} disabled={busy} onClick={() => toggleSport(item)} />
        </li>)}</ul>
      </div></aside>
    </div>
  </section>;
}

// ---------------------------------------------------------------- privacy page

function Privacy({ meta, session, T, lang }) {
  const show = lang === 'cs' ? tie : (text) => text;
  return <section className="page prose">
    <h1 className="title">{T('privacy_title')}</h1>
    {privacyText(lang, meta).map(([heading, paragraphs]) => <div key={heading}>
      <h2 className="sub-title">{heading}</h2>
      {paragraphs.map((text) => <p key={text}>{show(text)}</p>)}
    </div>)}
    {!session && <p><Link className="link" href="/auth/players">{T('btn_back_login')}</Link></p>}
  </section>;
}

// ---------------------------------------------------------------- my account

// Where a player uses their rights over their own data: correct it, take a copy, stop the
// league's e-mails, delete the account.
function AccountModal({ session, meta, request, refreshMe, T, lang, notify, onClose, onDeleted }) {
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(false);
  const attempt = async (run) => {
    setError('');
    try { await run(); } catch (err) { setError(translateApiError(lang, err.message)); }
  };
  const save = (event) => {
    event.preventDefault();
    const values = formValues(event);
    attempt(async () => {
      await request('/users/me', { method: 'PATCH', body: { name: values.name, phone: values.phone, ...(meta.mail ? { notify: !!values.notify } : {}) } });
      await refreshMe();
      notify(T('toast_account_saved')); onClose();
    });
  };
  const download = () => attempt(async () => {
    const data = await request('/users/me/export');
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
    Object.assign(document.createElement('a'), { href: url, download: 'rally-data.json' }).click();
    URL.revokeObjectURL(url);
  });
  const remove = (event) => {
    event.preventDefault();
    const password = formValues(event).password;
    attempt(async () => {
      await request('/users/me/delete', { method: 'POST', body: { current_password: password } });
      onDeleted();
    });
  };
  return <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="sheet" role="dialog" aria-modal="true" aria-label={T('btn_account')}>
      <button type="button" className="sheet-close" onClick={onClose} aria-label={T('modal_close')}><Ic name="x" size={20} /></button>
      {deleting ? <form className="form" onSubmit={remove}>
        <h2 className="sub-title">{T('btn_delete_account')}</h2>
        <p className="hint">{T('delete_account_hint')}</p>
        <label><span>{T('label_current_password')}</span><input type="password" name="password" required autoComplete="current-password" /></label>
        {error && <p className="form-error">{error}</p>}
        <div className="sheet-acts">
          <button className="btn btn-ink" type="submit">{T('btn_delete_account')}</button>
          <button className="btn btn-line" type="button" onClick={() => { setDeleting(false); setError(''); }}>{T('btn_keep')}</button>
        </div>
      </form> : <form className="form" onSubmit={save}>
        <h2 className="sub-title">{T('btn_account')}</h2>
        <label><span>{T('label_name')}</span><input type="text" name="name" required maxLength={100} defaultValue={session.me.name} autoComplete="name" /></label>
        <label><span>{T('label_phone')}</span><input type="tel" name="phone" maxLength={30} defaultValue={session.me.phone || ''} autoComplete="tel" /><small>{T('phone_hint')}</small></label>
        {meta.mail && <label className="tick"><input type="checkbox" name="notify" defaultChecked={session.me.notify} /><span>{T('account_notify')}</span></label>}
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit">{T('btn_save')}</button>
        <div className="sheet-more">
          <button type="button" className="link" onClick={download}>{T('btn_export')}</button>
          <button type="button" className="link" onClick={() => { setDeleting(true); setError(''); }}>{T('btn_delete_account')}</button>
          <Link className="link" href="/privacy" onClick={onClose}>{T('privacy_link')}</Link>
        </div>
      </form>}
    </div>
  </div>;
}

// ---------------------------------------------------------------- change password

function PasswordModal({ request, T, lang, notify, onClose }) {
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError('');
    const values = formValues(event);
    try {
      await request('/users/me/password', { method: 'POST', body: { current_password: values.current, new_password: values.next } });
      notify(T('toast_password_changed')); onClose();
    } catch (err) { setError(translateApiError(lang, err.message)); setBusy(false); }
  };
  return <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="sheet" role="dialog" aria-modal="true" aria-label={T('btn_change_password')}>
      <button type="button" className="sheet-close" onClick={onClose} aria-label={T('modal_close')}><Ic name="x" size={20} /></button>
      <form className="form" onSubmit={submit}>
        <h2 className="sub-title">{T('btn_change_password')}</h2>
        <label><span>{T('label_current_password')}</span><input type="password" name="current" required autoComplete="current-password" /></label>
        <label><span>{T('label_new_password')}</span><input type="password" name="next" required minLength={8} autoComplete="new-password" /><small>{T('register_hint')}</small></label>
        {error && <p className="form-error">{error}</p>}
        <button className="btn btn-ink btn-wide" type="submit" disabled={busy}>{T('btn_save')}</button>
      </form>
    </div>
  </div>;
}

// ---------------------------------------------------------------- result sheet

function MatchModal({ pairing, request, T, lang, onClose, onSaved }) {
  const max = pairing.bestOf || 5, needed = Math.ceil(max / 2);
  const [sets, setSets] = useState([BLANK_SET]);
  const [exact, setExact] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const mine = setsWon(sets, true), theirs = setsWon(sets, false);
  const decided = mine === needed || theirs === needed;
  const updateSet = (index, patch) => setSets((old) => old.map((set, i) => i === index ? { ...set, ...patch } : set));
  const submit = async (event) => {
    event.preventDefault(); setError('');
    if (!decided) { setError(T('error_incomplete_sets')); return; }
    setBusy(true);
    try {
      await request('/matches', { method: 'POST', body: {
        pairing_id: pairing.id,
        sets: sets.filter(setFilled).map((s) => ({ reporter_points: Number(s.reporter_points), opponent_points: Number(s.opponent_points) })),
      } });
      // the sheet stays up to say what happens next; the page behind it reloads meanwhile
      onSaved(); setSent(true);
    } catch (error) { setError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  const took = (set, byMe) => setsWon([set], byMe) === 1;
  const them = firstName(pairing.opponentName);
  const tally = <div className="tally">
    <b className={mine > theirs ? 'lead-side' : ''}>{T('you_word')}</b>
    <div className="tally-score d"><b>{mine}</b><i>:</i><b>{theirs}</b></div>
    <b className={theirs > mine ? 'lead-side' : ''}>{them}</b>
  </div>;
  return <div className="scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="sheet" role="dialog" aria-modal="true" aria-label={T('modal_title', { name: pairing.opponentName })}>
      <button type="button" className="sheet-close" onClick={onClose} aria-label={T('modal_close')}><Ic name="x" size={20} /></button>
      {sent ? <div className={`done${mine > theirs ? ' done-won' : ''}`}>
        <h2 className="sub-title">{T(mine > theirs ? 'done_win' : 'done_loss')}</h2>
        {tally}
        <p className="hint">{T('done_sub', { name: them })}</p>
        <button type="button" className="btn btn-ink btn-wide" onClick={onClose}>{T('btn_done')}</button>
      </div> : <>
        <h2 className="sub-title">{T('modal_kicker')}</h2>
        <p className="hint">{T('modal_best_of', { n: needed })}</p>
        {tally}
        <form onSubmit={submit}>
          <ol className={`sets${exact ? ' sets-exact' : ''}`}>{sets.map((set, i) => <li key={i} className="set">
            <span className="set-no d">{i + 1}</span>
            {exact ? <>
              <div className="set-exact">
                <input type="number" min="0" step="1" inputMode="numeric" aria-label={T('you_word')} value={set.reporter_points} onChange={(e) => updateSet(i, { reporter_points: e.target.value })} /><i>:</i>
                <input type="number" min="0" step="1" inputMode="numeric" aria-label={pairing.opponentName} value={set.opponent_points} onChange={(e) => updateSet(i, { opponent_points: e.target.value })} />
              </div>
              <button type="button" className="set-del" disabled={sets.length === 1} onClick={() => setSets((old) => old.filter((_, index) => index !== i))} aria-label={T('btn_remove_set')}><Ic name="x" size={16} /></button>
            </> : <div className="set-pick">
              <button type="button" aria-pressed={took(set, true)} className={took(set, true) ? 'on' : ''} onClick={() => setSets((old) => pickSet(old, i, true, max))}>{T('you_word')}</button>
              <button type="button" aria-pressed={took(set, false)} className={took(set, false) ? 'on' : ''} onClick={() => setSets((old) => pickSet(old, i, false, max))}>{them}</button>
            </div>}
          </li>)}</ol>
          <div className="sheet-tools">
            <button type="button" className="link" onClick={() => setExact((on) => !on)}>{T(exact ? 'btn_use_quick_pick' : 'btn_enter_exact_score')}</button>
            {exact && <button type="button" className="link" disabled={sets.length >= max} onClick={() => setSets((old) => [...old, BLANK_SET])}>{T('btn_add_set')}</button>}
          </div>
          {error && <p className="form-error">{error}</p>}
          {/* until somebody has enough sets the button says what is missing instead of just being grey */}
          <button className="btn btn-ink btn-wide" type="submit" disabled={busy || !decided}>{decided ? T('btn_submit_match') : plural(T, lang, 'sheet_missing', Math.max(1, needed - Math.max(mine, theirs)))}</button>
        </form>
      </>}
    </div>
  </div>;
}
