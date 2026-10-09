'use client';

import { useCallback, useEffect, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';
import Link from 'next/link';
import { api } from '../lib/api';
import { SPORT_ICONS, tr, translateApiError, matchesPlayedLabel } from '../lib/i18n';

const SPORTS = ['squash', 'badminton', 'table_tennis'];
const FEATURES = ['ladder', 'matchmaking', 'league'];
const TOKEN_KEY = 'rally_token';

function Icon({ sport }) {
  return <span aria-hidden="true" dangerouslySetInnerHTML={{ __html: SPORT_ICONS[sport] || '' }} />;
}
function Sport({ sport, T }) {
  return <><Icon sport={sport} />{T(`sport_${sport}`)}</>;
}
function Badge({ sport, T }) {
  return <span className={`badge badge-sport-${sport}`}><Sport sport={sport} T={T} /></span>;
}
function Empty({ children }) {
  return <p className="empty">{children}</p>;
}
function Heading({ eyebrow, title, T }) {
  return <div className="view-head"><p className="eyebrow">{T(eyebrow)}</p><h1 className="display">{T(title)}</h1></div>;
}
function SportTabs({ sports, selected, onSelect, T, all = false }) {
  return <div className="sport-tabs">
    {(all ? [''].concat(sports) : sports).map((sport) =>
      <button key={sport} type="button" className={`sport-tab${sport === selected ? ' active' : ''}`} onClick={() => onSelect(sport)}>
        {sport ? <Sport sport={sport} T={T} /> : T('filter_all_sports')}
      </button>)}
  </div>;
}
function formatDateTime(iso, lang) {
  return new Date(iso).toLocaleString(lang === 'cs' ? 'cs-CZ' : 'en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}
function formatWhen(iso, lang, T) {
  const minutes = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return T('time_just_now');
  if (minutes < 60) return lang === 'cs' ? `před ${minutes} min` : `${minutes}m ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return lang === 'cs' ? `před ${hours} h` : `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return lang === 'cs' ? `před ${days} d` : `${days}d ago`;
  return new Date(iso).toLocaleDateString(lang === 'cs' ? 'cs-CZ' : 'en-US');
}
function countdown(iso, T) {
  const ms = new Date(iso).getTime() - Date.now();
  if (ms <= 0) return T('countdown_resolving');
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
  return h ? T('countdown_hours', { h, m }) : T('countdown_minutes', { m });
}
function scoreline(sets, firstIsReporter) {
  return (sets || []).map((s) => firstIsReporter ? `${s.reporter_points}-${s.opponent_points}` : `${s.opponent_points}-${s.reporter_points}`).join(', ');
}
function formValues(event) {
  return Object.fromEntries(new FormData(event.currentTarget));
}

export default function Rally() {
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState(null);
  const [ready, setReady] = useState(false);
  const [lang, setLang] = useState('en');
  const [theme, setTheme] = useState('light');
  const [message, setMessage] = useState(null);
  const [matchOpts, setMatchOpts] = useState(null);
  const [connection, setConnection] = useState(null);
  const [reload, setReload] = useState(0);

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
    const savedTheme = localStorage.getItem('rally_theme');
    if (savedTheme === 'dark' || savedTheme === 'light') setTheme(savedTheme);
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) { setReady(true); return; }
    Promise.all([api('/users/me', { token }), api('/venue', { token }), api('/users', { token })])
      .then(([me, venue, users]) => setSession({ token, me, venue, users }))
      .catch(() => localStorage.removeItem(TOKEN_KEY))
      .finally(() => setReady(true));
  }, []);
  useEffect(() => { document.documentElement.lang = lang; localStorage.setItem('rally_lang', lang); }, [lang]);
  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('rally_theme', theme); }, [theme]);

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
      router.push('/dashboard');
      notify(T('toast_welcome', { name: me.name }));
    } catch (error) {
      localStorage.removeItem(TOKEN_KEY);
      throw error;
    }
  };
  const logout = () => {
    localStorage.removeItem(TOKEN_KEY);
    setSession(null);
    router.push('/auth/players');
  };

  const route = pathname.split('/')[1] || 'dashboard';
  const featureByRoute = { play: 'matchmaking', ladder: 'ladder', league: 'league' };
  const requestedView = ['dashboard', 'play', 'ladder', 'league', 'history', 'settings'].includes(route) ? route : 'dashboard';
  const view = session && ((requestedView === 'settings' && session.me.role !== 'admin') ||
    (featureByRoute[requestedView] && !session.venue.enabled_features.includes(featureByRoute[requestedView]))) ? 'dashboard' : requestedView;
  useEffect(() => {
    if (!ready || !session) return;
    if (route === 'auth' || route !== requestedView || view !== requestedView) {
      router.replace('/dashboard');
    }
  }, [ready, session, route, requestedView, view, router]);

  return <>
    <div className="toast-stack" aria-live="polite">
      {message && <div className={`toast in${message.type === 'error' ? ' toast-error' : ''}`}>{message.text}</div>}
    </div>
    <header className="topbar"><div className="topbar-inner">
      <Link href={session ? '/dashboard' : '/auth/players'} className="wordmark">Rally</Link>
      {session && <nav className="nav">
        {[['dashboard', 'nav_dashboard'], ['play', 'nav_play'], ['ladder', 'nav_ladder'], ['league', 'nav_league'], ['history', 'nav_history'], ['settings', 'nav_settings']]
          .filter(([name]) => name !== 'settings' || session.me.role === 'admin')
          .filter(([name]) => !featureByRoute[name] || session.venue.enabled_features.includes(featureByRoute[name]))
          .map(([name, key]) => <Link key={name} href={`/${name}`} className={view === name ? 'active' : ''}>{T(key)}</Link>)}
      </nav>}
      <div className="topbar-actions">
        {session && <><button className="btn btn-primary btn-small" onClick={() => setMatchOpts({})}>{T('btn_log_match')}</button>
          <span className="user-chip">{session.me.name}</span>
          <button className="btn btn-ghost btn-small" onClick={logout}>{T('btn_logout')}</button></>}
      </div>
      <div className="topbar-controls"><div className="lang-select-wrap">
        <select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Language"><option value="en">English</option><option value="cs">Čeština</option></select>
      </div><div className="theme-switch" role="group" aria-label="Color theme">
        <button type="button" className={`theme-switch-btn${theme === 'light' ? ' active' : ''}`} onClick={() => setTheme('light')} aria-label="Light">☀</button>
        <button type="button" className={`theme-switch-btn${theme === 'dark' ? ' active' : ''}`} onClick={() => setTheme('dark')} aria-label="Dark">☾</button>
      </div></div>
    </div></header>
    <main id="app">
      {!ready ? null : !session ? <Auth club={pathname === '/auth/club'} request={request} login={login} T={T} lang={lang} fail={fail} /> :
        view === 'dashboard' ? <Dashboard key={reload} session={session} request={request} refreshMe={refreshMe} T={T} lang={lang} fail={fail} notify={notify} /> :
        view === 'ladder' ? <Ladder session={session} request={request} T={T} fail={fail} /> :
        view === 'history' ? <History session={session} request={request} T={T} lang={lang} fail={fail} /> :
        view === 'play' ? <Play session={session} request={request} T={T} lang={lang} fail={fail} notify={notify} showConnection={setConnection} /> :
        view === 'league' ? <League key={reload} session={session} request={request} T={T} lang={lang} fail={fail} notify={notify} openMatch={setMatchOpts} /> :
        view === 'settings' ? <Settings session={session} request={request} T={T} lang={lang} fail={fail} notify={notify} updateVenue={updateVenue} /> : null}
    </main>
    {matchOpts && session && <MatchModal session={session} request={request} T={T} lang={lang} notify={notify} options={matchOpts} onClose={() => setMatchOpts(null)} onSaved={async () => { await refreshMe(); setReload((n) => n + 1); }} />}
    {connection && <div className="modal-backdrop open" onMouseDown={(e) => { if (e.target === e.currentTarget) setConnection(null); }}>
      <div className="modal connection-modal" role="dialog" aria-modal="true"><button className="modal-close" onClick={() => setConnection(null)}>{T('modal_close')}</button>
        <div className="connection-modal-body"><div className="connection-badge"><Icon sport={connection.sport} /></div>
          <h2>{T('connection_headline', { name: connection.name })}</h2><p className="connection-rating">{Math.round(connection.rating)}</p>
          <p>{T('connection_hint', { sport: T(`sport_${connection.sport}`) })}</p><p className="connection-email">{connection.phone?.trim() || connection.email}</p>
        </div></div></div>}
  </>;
}

function Auth({ club, request, login, T, lang, fail }) {
  const [tab, setTab] = useState('login');
  const [error, setError] = useState('');
  const [choice, setChoice] = useState(null);
  const [venueQuery, setVenueQuery] = useState('');
  const [venues, setVenues] = useState([]);
  const [venueId, setVenueId] = useState(null);
  const [venueOpen, setVenueOpen] = useState(false);
  const [venueHighlight, setVenueHighlight] = useState(-1);
  const [address, setAddress] = useState('');
  const [addresses, setAddresses] = useState([]);
  const [coords, setCoords] = useState(null);
  const [locationStatus, setLocationStatus] = useState('');
  const selectVenue = (venue) => { setVenueId(venue.id); setVenueQuery(venue.name); setVenueOpen(false); };
  const venueKeyDown = (event) => {
    if (event.key === 'Escape') setVenueOpen(false);
    if (!venues.length) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); setVenueOpen(true);
      setVenueHighlight((index) => (index + (event.key === 'ArrowDown' ? 1 : -1) + venues.length) % venues.length);
    }
    if (event.key === 'Enter' && venueOpen) { event.preventDefault(); selectVenue(venues[venueHighlight < 0 ? 0 : venueHighlight]); }
  };
  useEffect(() => { setTab('login'); setError(''); setChoice(null); }, [club]);
  useEffect(() => {
    if (tab !== 'join') return;
    const timer = setTimeout(() => request(`/venues?q=${encodeURIComponent(venueQuery)}`, { auth: false })
      .then(setVenues).catch(() => setVenues([])), 200);
    return () => clearTimeout(timer);
  }, [venueQuery, tab, request]);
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
      await login(result.token);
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
          latitude: coords?.lat ?? null, longitude: coords?.lon ?? null,
        } });
        await login(result.token);
      } else {
        if (!venueId) { setError(T('error_select_venue')); return; }
        await request('/auth/register', { method: 'POST', auth: false, body: {
          venue_id: venueId, name: values.name, email: values.email, password: values.password, phone: values.phone || null,
        } });
        const result = await request('/auth/login', { method: 'POST', auth: false, body: { email: values.email, password: values.password, venue_id: venueId } });
        await login(result.token);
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
  return <section className="view"><div className="auth-wrap">
    <p className="eyebrow">{T('brand_tagline')}</p><h1 className="display">{T('hero_title')}</h1><p className="lede">{T('hero_lede')}</p>
    <div className="auth-card">
      <div className="tabs" role="tablist">
        <button className={`tab${tab === 'login' ? ' active' : ''}`} onClick={() => { setTab('login'); setError(''); }}>{T('tab_login')}</button>
        <button className={`tab${tab !== 'login' ? ' active' : ''}`} onClick={() => { setTab(club ? 'newvenue' : 'join'); setError(''); }}>{T(club ? 'tab_new_venue' : 'tab_join_venue')}</button>
      </div>
      {tab === 'login' ? <form className="auth-form" onSubmit={onLogin}>
        <label><span>{T('label_email')}</span><input type="email" name="email" required autoComplete="email" /></label>
        <label><span>{T('label_password')}</span><input type="password" name="password" required autoComplete="current-password" /></label>
        {choice && <div className="card-list"><p className="form-hint">{T('choose_venue_hint')}</p>
          {choice.venues.map((v) => <button key={v.id} type="button" className="btn btn-ghost btn-small" onClick={() => onLogin(null, v.id)}>{v.name}</button>)}
        </div>}
        <p className="form-error">{error}</p><button className="btn btn-primary" type="submit">{T('btn_login')}</button>
      </form> : <form className="auth-form" onSubmit={onRegister}>
        {club && <label><span>{T('label_venue_name')}</span><input type="text" name="venue_name" required /></label>}
        <label><span>{T(club ? 'label_your_name' : 'label_name')}</span><input type="text" name="name" required autoComplete="name" /></label>
        {!club && <label><span>{T('label_venue')}</span><div className="combobox">
          <input value={venueQuery} onFocus={() => setVenueOpen(true)} onBlur={() => setTimeout(() => setVenueOpen(false), 150)} onKeyDown={venueKeyDown} onChange={(e) => { setVenueQuery(e.target.value); setVenueId(null); setVenueHighlight(-1); setVenueOpen(true); }} placeholder={T('venue_search_placeholder')} autoComplete="off" role="combobox" aria-expanded={venueOpen && !venueId} />
          {venueOpen && !venueId && <div className="combobox-list" role="listbox">{venues.length ? venues.map((v, index) =>
            <div key={v.id} role="option" aria-selected={index === venueHighlight} className={`combobox-item${index === venueHighlight ? ' highlighted' : ''}`} onMouseDown={(e) => { e.preventDefault(); selectVenue(v); }}>{v.name}</div>) : <div className="combobox-empty">{T('venue_no_matches')}</div>}</div>}
        </div></label>}
        <label><span>{T('label_email')}</span><input type="email" name="email" required autoComplete="email" /></label>
        <label><span>{T('label_password')}</span><input type="password" name="password" required minLength={8} autoComplete="new-password" /></label>
        <p className="form-hint">{T('register_hint')}</p>
        <label><span>{T('label_phone')}</span><input type="tel" name="phone" autoComplete="tel" /></label>
        <p className="form-hint">{T('phone_hint')}</p>
        {club && <><label><span>{T('label_address')}</span><div className="combobox">
          <input value={address} onChange={(e) => { setAddress(e.target.value); setCoords(null); }} placeholder={T('address_search_placeholder')} autoComplete="off" />
          {!!addresses.length && <div className="combobox-list">{addresses.map((item) =>
            <div key={item.label} className="combobox-item" onMouseDown={(e) => { e.preventDefault(); setAddress(item.label); setCoords({ lon: item.coords[0], lat: item.coords[1] }); setAddresses([]); }}>{item.label}</div>)}</div>}
        </div></label><button type="button" className="btn btn-ghost btn-small" onClick={useLocation}>{T('btn_use_location')}</button><p className="form-hint">{locationStatus}</p></>}
        <p className="form-error">{error}</p><button className="btn btn-primary" type="submit">{T(club ? 'btn_register_venue' : 'btn_join_venue')}</button>
      </form>}
    </div>
    <p className="auth-switch"><Link href={club ? '/auth/players' : '/auth/club'}>{T(club ? 'auth_switch_to_players' : 'auth_switch_to_club')}</Link></p>
  </div></section>;
}

function Dashboard({ session, request, refreshMe, T, lang, fail, notify }) {
  const { me, venue, users } = session;
  const [matches, setMatches] = useState([]);
  const [busy, setBusy] = useState(null);
  const load = useCallback(() => request(`/matches?user_id=${me.id}`).then(setMatches).catch(fail), [request, me.id, fail]);
  useEffect(() => { load(); }, [load]);
  const respond = async (match, action) => {
    setBusy(match.id);
    try {
      await request(`/matches/${match.id}/${action}`, { method: 'POST' });
      await refreshMe(); await load();
      notify(T(action === 'confirm' ? 'toast_confirmed' : 'toast_disputed'));
    } catch (error) { fail(error); } finally { setBusy(null); }
  };
  const names = new Map(users.map((u) => [u.id, u.name]));
  const title = (m, responder) => {
    const other = names.get(responder ? m.reporter_id : m.opponent_id) || `Player #${responder ? m.reporter_id : m.opponent_id}`;
    return T(m.winner_id === me.id ? 'match_title_you_beat' : 'match_title_beat_you', { name: other });
  };
  const needs = matches.filter((m) => m.status === 'pending' && m.opponent_id === me.id);
  const waiting = matches.filter((m) => m.status === 'pending' && m.reporter_id === me.id);
  const hour = new Date().getHours();
  return <section className="view"><div className="view-inner">
    <div className="view-head"><p className="eyebrow">{T(hour < 12 ? 'greeting_morning' : hour < 18 ? 'greeting_afternoon' : 'greeting_evening')}</p><h1 className="display">{me.name}</h1></div>
    {venue.enabled_features.includes('ladder') && <div className="rating-row">{venue.enabled_sports.map((sport) => {
      const rating = me.ratings.find((r) => r.sport === sport) || { rating: 1500, matches_played: 0 };
      return <div key={sport} className="rating-card" style={{ '--sport-color': `var(--sport-${sport})` }}>
        <p className="sport-name"><Sport sport={sport} T={T} /></p><div className="rating-number">{Math.round(rating.rating)}</div>
        <p className="rating-meta">{matchesPlayedLabel(lang, rating.matches_played)}</p>
      </div>;
    })}</div>}
    <div className="dash-grid"><div className="panel"><h2>{T('panel_needs_title')}</h2><p className="panel-sub">{T('panel_needs_sub')}</p>
      <div className="card-list">{needs.length ? needs.map((m) => <div key={m.id} className="match-card">
        <div className="match-card-top"><span className="match-title">{title(m, true)}</span><Badge sport={m.sport} T={T} /></div>
        <p className="scoreline">{scoreline(m.sets, false)}</p><p className="match-meta">{countdown(m.confirm_deadline, T)}</p>
        <div className="match-actions"><button className="btn btn-confirm btn-small" disabled={busy === m.id} onClick={() => respond(m, 'confirm')}>{T('btn_confirm')}</button>
          <button className="btn btn-dispute btn-small" disabled={busy === m.id} onClick={() => respond(m, 'dispute')}>{T('btn_dispute')}</button></div>
      </div>) : <Empty>{T('empty_needs')}</Empty>}</div>
    </div><div className="panel"><h2>{T('panel_waiting_title')}</h2><p className="panel-sub">{T('panel_waiting_sub')}</p>
      <div className="card-list">{waiting.length ? waiting.map((m) => <div key={m.id} className="match-card">
        <div className="match-card-top"><span className="match-title">{title(m, false)}</span><Badge sport={m.sport} T={T} /></div>
        <p className="scoreline">{scoreline(m.sets, true)}</p><p className="match-meta">{T('match_waiting_meta', { countdown: countdown(m.confirm_deadline, T) })}</p>
      </div>) : <Empty>{T('empty_waiting')}</Empty>}</div>
    </div></div>
  </div></section>;
}

function Ladder({ session, request, T, fail }) {
  const [sport, setSport] = useState(session.venue.enabled_sports[0]);
  const [rows, setRows] = useState([]);
  useEffect(() => { request(`/ladder/${sport}`).then(setRows).catch(fail); }, [request, sport, fail]);
  return <section className="view"><div className="view-inner"><Heading eyebrow="ladder_eyebrow" title="ladder_title" T={T} />
    <SportTabs sports={session.venue.enabled_sports} selected={sport} onSelect={setSport} T={T} />
    <div className="ladder-list">{rows.length ? rows.map((r) => <div key={r.user_id} className="ladder-row">
      <div className="ladder-rank">{r.rank}</div><div className="ladder-name">{r.name}{r.user_id === session.me.id && T('you_suffix')}</div>
      <div className="ladder-rating">{Math.round(r.rating)}</div><div className="ladder-played">{T('ladder_played', { n: r.matches_played })}</div>
    </div>) : <Empty>{T('empty_ladder')}</Empty>}</div>
  </div></section>;
}

function History({ session, request, T, lang, fail }) {
  const [sport, setSport] = useState('');
  const [matches, setMatches] = useState([]);
  useEffect(() => { request(`/matches${sport ? `?sport=${sport}` : ''}`).then(setMatches).catch(fail); }, [request, sport, fail]);
  const names = new Map(session.users.map((u) => [u.id, u.name]));
  return <section className="view"><div className="view-inner"><Heading eyebrow="history_eyebrow" title="history_title" T={T} />
    <SportTabs sports={session.venue.enabled_sports} selected={sport} onSelect={setSport} all T={T} />
    <div className="card-list">{matches.length ? matches.map((m) => {
      const loserId = m.winner_id === m.reporter_id ? m.opponent_id : m.reporter_id;
      const winner = names.get(m.winner_id) || `Player #${m.winner_id}`, loser = names.get(loserId) || `Player #${loserId}`;
      const rating = m.rating_winner_after != null ? <>{winner} <span className="delta up">+{Math.round(m.rating_winner_after - m.rating_winner_before)}</span>, {loser} <span className="delta down">{Math.round(m.rating_loser_after - m.rating_loser_before)}</span></> : T(m.status === 'voided' ? 'delta_no_change' : 'delta_awaiting');
      return <div key={m.id} className="match-card"><div className="match-card-top"><span className="match-title">{T('match_beat', { winner, loser })}</span><Badge sport={m.sport} T={T} /></div>
        <p className="scoreline">{scoreline(m.sets, m.winner_id === m.reporter_id)}</p>
        <p className="match-meta">{formatWhen(m.created_at, lang, T)}, <span className={`badge badge-${m.status}`}>{T(`status_${m.status}`)}</span></p>
        <p className="match-meta">{rating}</p>
      </div>;
    }) : <Empty>{T('empty_history')}</Empty>}</div>
  </div></section>;
}

function Play({ session, request, T, lang, fail, notify, showConnection }) {
  const [availability, setAvailability] = useState([]);
  const [sport, setSport] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [connections, setConnections] = useState([]);
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    try {
      const [a, c] = await Promise.all([request('/availability/me'), request('/matchmaking/connections')]);
      setAvailability(a); setConnections(c);
    } catch (error) { fail(error); }
  }, [request, fail]);
  useEffect(() => { load(); }, [load]);
  const browse = async (selected) => {
    setSport(selected);
    try { setCandidates(await request(`/matchmaking/${selected}/candidates`)); } catch (error) { fail(error); }
  };
  const availabilityAction = async (selected, action) => {
    setBusy(true);
    try {
      if (action === 'on') {
        await request('/availability', { method: 'POST', body: { sport: selected } });
        notify(T('toast_availability_on', { sport: T(`sport_${selected}`) }));
        await load(); await browse(selected);
      } else if (action === 'off') {
        await request(`/availability/${selected}`, { method: 'DELETE' });
        notify(T('toast_availability_off', { sport: T(`sport_${selected}`) }));
        if (sport === selected) { setSport(null); setCandidates([]); }
        await load();
      } else await browse(selected);
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const swipe = async (direction) => {
    if (!sport || !candidates.length) return;
    setBusy(true);
    try {
      const result = await request(`/matchmaking/${sport}/swipe`, { method: 'POST', body: { target_user_id: candidates[0].user_id, direction } });
      if (result.matched) {
        notify(T('toast_connected', { name: result.connection.name }));
        showConnection(result.connection); setSport(null); setCandidates([]); await load();
      } else setCandidates((old) => old.slice(1));
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  return <section className="view"><div className="view-inner"><Heading eyebrow="play_eyebrow" title="play_title" T={T} />
    <div className="availability-row">{session.venue.enabled_sports.map((item) => {
      const active = availability.find((a) => a.sport === item);
      const remaining = active ? Math.max(0, new Date(active.expires_at).getTime() - Date.now()) : 0;
      const h = Math.floor(remaining / 3600000), m = Math.floor((remaining % 3600000) / 60000);
      return <div key={item} className="availability-card" style={{ '--sport-color': `var(--sport-${item})` }}>
        <p className="sport-name"><Sport sport={item} T={T} /></p>
        <p className={`availability-status${active ? ' is-active' : ''}`}>{active ? T('availability_on', { time: h ? `${h}h ${m}m` : `${m}m` }) : T('availability_off')}</p>
        <div className="availability-card-actions">
          {active ? <><button className="btn btn-primary btn-small" disabled={busy} onClick={() => availabilityAction(item, 'browse')}>{T('btn_browse')}</button>
            <button className="btn btn-ghost btn-small" disabled={busy} onClick={() => availabilityAction(item, 'off')}>{T('btn_availability_off')}</button></> :
            <button className="btn btn-primary btn-small" disabled={busy} onClick={() => availabilityAction(item, 'on')}>{T('btn_availability_on')}</button>}
        </div>
      </div>;
    })}</div>
    {sport && <div className="swipe-area"><div className="swipe-stack">
      {candidates.length ? candidates.slice(0, 2).map((c, i) => <div key={c.user_id} className={`swipe-card stack-${i}`}>
        <p className="swipe-name">{c.name}</p><p className="swipe-rating">{Math.round(c.rating)}</p>
        <p className="swipe-meta">{matchesPlayedLabel(lang, c.matches_played)}</p><p className="swipe-meta">{T('swipe_rating_diff', { n: Math.round(c.rating_diff) })}</p>
      </div>) : <div className="swipe-card stack-0"><p className="swipe-empty">{T('swipe_empty')}</p></div>}
    </div><div className="swipe-actions">
      <button className="swipe-btn swipe-pass" aria-label="Pass" disabled={busy || !candidates.length} onClick={() => swipe('pass')}>✕</button>
      <button className="swipe-btn swipe-like" aria-label="Like" disabled={busy || !candidates.length} onClick={() => swipe('like')}>♥</button>
    </div></div>}
    <div className="panel"><h2>{T('connections_title')}</h2><p className="panel-sub">{T('connections_sub')}</p>
      <div className="card-list">{connections.length ? connections.map((c) => <div key={`${c.user_id}-${c.sport}`} className="match-card connection-card">
        <div className="connection-card-info"><span className="connection-card-name">{c.name}</span><span className="connection-card-email">{c.phone?.trim() || c.email}</span></div>
        <Badge sport={c.sport} T={T} />
      </div>) : <Empty>{T('empty_connections')}</Empty>}</div>
    </div>
  </div></section>;
}

function League({ session, request, T, lang, fail, notify, openMatch }) {
  const [sport, setSport] = useState(session.venue.enabled_sports[0]);
  const [participation, setParticipation] = useState(null);
  const [league, setLeague] = useState(null);
  const [group, setGroup] = useState(null);
  const [reschedule, setReschedule] = useState(null);
  const [slots, setSlots] = useState([]);
  const [selectedSlots, setSelectedSlots] = useState([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => request(`/league/current?sport=${sport}`).then((data) => { setLeague(data); setGroup(null); }).catch(fail), [request, sport, fail]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { request('/league/participation/me').then(setParticipation).catch(fail); }, [request, fail]);
  const toggleParticipation = async () => {
    setBusy(true);
    const joined = participation.includes(sport);
    try {
      await request(`/league/participation/${sport}`, { method: joined ? 'DELETE' : 'POST' });
      setParticipation((old) => joined ? old.filter((item) => item !== sport) : [...old, sport]);
      notify(T(joined ? 'toast_league_left' : 'toast_league_joined'));
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const viewGroup = async (id) => {
    if (league.group?.id === id) { setGroup(null); return; }
    try { setGroup(await request(`/league/groups/${id}`)); } catch (error) { fail(error); }
  };
  const respond = async (id, accept, slot) => {
    setBusy(true);
    try {
      await request(`/league/reschedules/${id}/respond`, { method: 'POST', body: accept ? { accept: true, accepted_slot: slot } : { accept: false } });
      notify(T(accept ? 'toast_reschedule_accepted' : 'toast_reschedule_declined'));
      await load();
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const openReschedule = async (fixtureId) => {
    setReschedule(fixtureId); setSelectedSlots([]); setSlots([]); setError('');
    try { setSlots((await request(`/league/slots?season_id=${league.season.id}`)).slice(0, 60)); }
    catch (error) { setError(translateApiError(lang, error.message)); }
  };
  const toggleSlot = (index) => setSelectedSlots((old) => old.includes(index) ? old.filter((i) => i !== index) : old.length < 3 ? [...old, index] : old);
  const propose = async () => {
    if (!selectedSlots.length) { setError(T('error_select_slot')); return; }
    setBusy(true); setError('');
    try {
      await request(`/league/fixtures/${reschedule}/reschedule`, { method: 'POST', body: { proposed_slots: selectedSlots.map((index) => slots[index]) } });
      notify(T('toast_reschedule_proposed')); setReschedule(null); await load();
    } catch (error) { setError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  const standings = group?.standings || league?.group?.standings || [];
  const groupName = group?.name || league?.group?.name;
  return <section className="view"><div className="view-inner"><Heading eyebrow="league_eyebrow" title="league_title" T={T} />
    <SportTabs sports={session.venue.enabled_sports} selected={sport} onSelect={setSport} T={T} />
    <div className="panel"><h2>{T('league_participation_title')}</h2>
      <p className="panel-sub">{participation === null ? '' : T(participation.includes(sport) ? 'league_participation_on' : 'league_participation_off')}</p>
      <button className="btn btn-primary btn-small" disabled={busy || participation === null} onClick={toggleParticipation}>
        {T(participation?.includes(sport) ? 'btn_league_leave' : 'btn_league_join')}
      </button>
    </div>
    {league && !league.season ? <div className="panel"><Empty>{T('league_no_season')}</Empty></div> : league?.season && <>
      <div className="panel"><h2>{groupName ? T('league_group_label', { name: groupName }) : T('league_not_in_group')} {group && <button className="btn btn-ghost btn-small" onClick={() => setGroup(null)}>{T('btn_back_to_my_group')}</button>}</h2>
        <p className="panel-sub">{T('league_standings_sub')}</p><div className="ladder-list league-standings">
          {standings.length ? standings.map((r) => <div key={r.user_id} className="ladder-row league-standings-row">
            <div className="ladder-rank">{r.rank}</div><div className="ladder-name">{r.name}{r.user_id === session.me.id && T('you_suffix')}</div>
            <div className="ladder-rating">{Math.round(r.rating)}</div><div className="league-standing-record">{T('league_record', { won: r.won, lost: r.lost, played: r.played })}</div>
          </div>) : <Empty>{T('empty_ladder')}</Empty>}
        </div>
      </div>
      <div className="panel"><h2>{T('league_fixtures_title')}</h2><p className="panel-sub">{T('league_format_note', { n: league.season.format_sets, needed: Math.floor((league.season.format_sets + 1) / 2) })}</p>
        <div className="card-list">{league.group ? league.my_fixtures.length ? league.my_fixtures.map((f) => {
          const opp = f.player_a_id === session.me.id ? { id: f.player_b_id, name: f.player_b_name } : { id: f.player_a_id, name: f.player_a_name };
          const incoming = f.pending_reschedule && f.pending_reschedule.requester_id !== session.me.id;
          const mine = f.pending_reschedule && !incoming;
          return <div key={f.id} className="match-card fixture-row">
            <div className="match-card-top"><span className="match-title">{opp.name}</span><span className={`badge badge-fixture-${f.status}`}>{T(`fixture_status_${f.status}`)}</span></div>
            <p className="match-meta">{formatDateTime(f.scheduled_at, lang)} · {T('label_court_n', { n: f.court })}</p>
            {incoming && <div className="reschedule-proposal"><p className="form-hint">{T('reschedule_incoming', { name: opp.name })}</p>
              {f.pending_reschedule.proposed_slots.map((slot, i) => <button key={i} className="btn btn-ghost btn-small" disabled={busy} onClick={() => respond(f.pending_reschedule.id, true, slot)}>{formatDateTime(slot.starts_at, lang)} · {T('label_court_n', { n: slot.court })}</button>)}
              <button className="btn btn-ghost btn-small" disabled={busy} onClick={() => respond(f.pending_reschedule.id, false, null)}>{T('btn_decline')}</button>
            </div>}
            {mine && <p className="form-hint">{T('reschedule_pending_sent')}</p>}
            {f.status === 'scheduled' && <div className="match-actions">
              <button className="btn btn-primary btn-small" onClick={() => openMatch({ opponentId: opp.id, sport })}>{T('btn_log_match')}</button>
              {!mine && <button className="btn btn-ghost btn-small" onClick={() => openReschedule(f.id)}>{T('btn_request_new_time')}</button>}
            </div>}
          </div>;
        }) : <Empty>{T('league_no_fixtures')}</Empty> : <Empty>{T('league_not_in_group')}</Empty>}</div>
      </div>
      <div className="panel"><h2>{T('league_other_groups_title')}</h2><div className="card-list">
        {league.other_groups.length ? league.other_groups.map((g) => <button key={g.id} className="btn btn-ghost btn-small" onClick={() => viewGroup(g.id)}>{T('league_group_label', { name: g.name })}</button>) : <Empty>{T('league_no_other_groups')}</Empty>}
      </div></div>
    </>}
  </div>
  {reschedule !== null && <div className="modal-backdrop open" onMouseDown={(e) => { if (e.currentTarget === e.target) setReschedule(null); }}>
    <div className="modal" role="dialog" aria-modal="true"><button className="modal-close" onClick={() => setReschedule(null)}>{T('modal_close')}</button>
      <h2>{T('reschedule_modal_title')}</h2><p className="form-hint">{T('reschedule_modal_hint')}</p>
      <div className="card-list reschedule-slot-list">{slots.length ? slots.map((slot, i) => <button key={`${slot.starts_at}-${slot.court}`} className={`btn btn-ghost btn-small reschedule-slot-btn${selectedSlots.includes(i) ? ' active' : ''}`} onClick={() => toggleSlot(i)}>{formatDateTime(slot.starts_at, lang)} · {T('label_court_n', { n: slot.court })}</button>) : <Empty>{T('reschedule_no_slots')}</Empty>}</div>
      <p className="form-error">{error}</p><button className="btn btn-primary" disabled={busy} onClick={propose}>{T('btn_propose_times')}</button>
    </div></div>}
  </section>;
}

function Settings({ session, request, T, lang, fail, notify, updateVenue }) {
  const { venue } = session;
  const [busy, setBusy] = useState(false);
  const [scheduleError, setScheduleError] = useState('');
  const [seasonError, setSeasonError] = useState('');
  const [courtCounts, setCourtCounts] = useState(venue.court_counts);
  const [sport, setSport] = useState(venue.enabled_sports[0]);
  const [preview, setPreview] = useState(null);
  const toggle = async (kind, value) => {
    const key = kind === 'sports' ? 'enabled_sports' : 'enabled_features';
    const current = venue[key];
    const next = current.includes(value) ? current.filter((item) => item !== value) : [...current, value];
    if (kind === 'sports' && !next.length) { notify(T('error_need_one_sport'), 'error'); return; }
    setBusy(true);
    try {
      updateVenue(await request(`/venue/${kind}`, { method: 'PATCH', body: { [key]: next } }));
      notify(T(kind === 'sports' ? 'toast_sports_updated' : 'toast_features_updated'));
      if (kind === 'sports' && !next.includes(sport)) setSport(next[0]);
    } catch (error) { fail(error); } finally { setBusy(false); }
  };
  const saveSchedule = async (event) => {
    event.preventDefault(); setBusy(true); setScheduleError('');
    const values = formValues(event);
    try {
      const updated = await request('/venue/scheduling', { method: 'PATCH', body: {
        court_counts: Object.fromEntries(SPORTS.map((item) => [item, Number(courtCounts[item])])),
        open_time: values.open_time, close_time: values.close_time, slot_minutes: Number(values.slot_minutes),
      } });
      updateVenue({ ...venue, ...updated }); notify(T('toast_scheduling_updated'));
    } catch (error) { setScheduleError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  const endsAt = (date) => new Date(`${date}T23:59:59`).toISOString();
  const previewSeason = async (event) => {
    const date = event.currentTarget.form.elements.ends_at.value;
    if (!sport || !date) { setSeasonError(T('error_season_missing_fields')); return; }
    setBusy(true); setSeasonError('');
    try { setPreview(await request(`/league/seasons/preview?sport=${sport}&ends_at=${encodeURIComponent(endsAt(date))}`)); }
    catch (error) { setSeasonError(translateApiError(lang, error.message)); setPreview(null); } finally { setBusy(false); }
  };
  const createSeason = async (event) => {
    event.preventDefault(); setBusy(true); setSeasonError('');
    const form = event.currentTarget;
    try {
      const values = formValues(event);
      await request('/league/seasons', { method: 'POST', body: { sport, ends_at: endsAt(values.ends_at), format_sets: Number(values.format_sets) } });
      notify(T('toast_season_started')); setPreview(null); form.reset();
    } catch (error) { setSeasonError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  return <section className="view"><div className="view-inner">
    <div className="view-head"><p className="eyebrow">{T('settings_eyebrow')}</p><h1 className="display">{venue.name}</h1>
      <p className="lede">{[venue.address, venue.latitude != null && venue.longitude != null ? `${venue.latitude.toFixed(4)}, ${venue.longitude.toFixed(4)}` : null].filter(Boolean).join(' | ')}</p>
    </div>
    <div className="panel"><h2>{T('settings_sports_title')}</h2><p className="panel-sub">{T('settings_sports_sub')}</p><div className="card-list">
      {SPORTS.map((item) => <div key={item} className="match-card sport-toggle-row"><span className="sport-toggle-info"><Sport sport={item} T={T} /></span>
        <button type="button" className={`sport-toggle-switch${venue.enabled_sports.includes(item) ? ' on' : ''}`} aria-label={T(`sport_${item}`)} aria-pressed={venue.enabled_sports.includes(item)} disabled={busy} onClick={() => toggle('sports', item)} />
      </div>)}
    </div></div>
    <div className="panel"><h2>{T('settings_features_title')}</h2><p className="panel-sub">{T('settings_features_sub')}</p><div className="card-list">
      {FEATURES.map((item) => <div key={item} className="match-card sport-toggle-row"><span className="sport-toggle-info">{T(`feature_${item}`)}</span>
        <button type="button" className={`sport-toggle-switch${venue.enabled_features.includes(item) ? ' on' : ''}`} aria-label={T(`feature_${item}`)} aria-pressed={venue.enabled_features.includes(item)} disabled={busy} onClick={() => toggle('features', item)} />
      </div>)}
    </div></div>
    {venue.enabled_features.includes('league') && <>
      <div className="panel"><h2>{T('settings_scheduling_title')}</h2><p className="panel-sub">{T('settings_scheduling_sub')}</p>
        <form className="auth-form" onSubmit={saveSchedule}><div className="card-list">
          {SPORTS.map((item) => <div key={item} className="match-card sport-toggle-row"><span className="sport-toggle-info"><Sport sport={item} T={T} /></span>
            <input className="court-count-input" type="number" min="1" value={courtCounts[item] ?? 1} onChange={(e) => setCourtCounts((old) => ({ ...old, [item]: e.target.value }))} /></div>)}
        </div>
        <label><span>{T('label_open_time')}</span><input type="time" name="open_time" defaultValue={venue.open_time} required /></label>
        <label><span>{T('label_close_time')}</span><input type="time" name="close_time" defaultValue={venue.close_time} required /></label>
        <label><span>{T('label_slot_minutes')}</span><input type="number" name="slot_minutes" min="5" step="5" defaultValue={venue.slot_minutes} required /></label>
        <p className="form-error">{scheduleError}</p><button className="btn btn-primary btn-small" disabled={busy} type="submit">{T('btn_save_scheduling')}</button>
      </form></div>
      <div className="panel"><h2>{T('settings_league_title')}</h2><p className="panel-sub">{T('settings_league_sub')}</p>
        <form className="auth-form" onSubmit={createSeason}><label><span>{T('label_sport')}</span></label>
          <div className="segmented sport-picker">{venue.enabled_sports.map((item) => <button key={item} type="button" className={sport === item ? 'active' : ''} onClick={() => { setSport(item); setPreview(null); }}>{T(`sport_${item}`)}</button>)}</div>
          <label><span>{T('label_season_ends')}</span><input type="date" name="ends_at" onChange={() => setPreview(null)} required /></label>
          <label><span>{T('label_format_sets')}</span><select name="format_sets" defaultValue="5"><option value="3">3</option><option value="5">5</option></select></label>
          <button className="btn btn-ghost btn-small" type="button" disabled={busy} onClick={previewSeason}>{T('btn_preview_season')}</button>
          {preview && <div className="form-hint">{T('season_preview_summary', { eligible: preview.eligible_count, groups: preview.group_sizes.length, fixtures: preview.fixture_count })} {!preview.feasible && T('season_preview_infeasible', { slots: preview.slot_count })}</div>}
          <p className="form-error">{seasonError}</p><button className="btn btn-primary btn-small" type="submit" disabled={busy || !preview?.feasible || preview.eligible_count < 2}>{T('btn_start_season')}</button>
        </form>
      </div>
    </>}
  </div></section>;
}

function MatchModal({ session, request, T, lang, notify, options, onClose, onSaved }) {
  const { me, venue, users } = session;
  const [sport, setSport] = useState(options.sport || venue.enabled_sports[0]);
  const [opponentId, setOpponentId] = useState(options.opponentId || null);
  const [query, setQuery] = useState(users.find((u) => u.id === options.opponentId)?.name || '');
  const [listOpen, setListOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const [sets, setSets] = useState([{ reporter_points: '', opponent_points: '', exact: false }]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const opponent = users.find((u) => u.id === opponentId);
  const choices = users.filter((u) => u.id !== me.id && u.name.toLowerCase().includes(query.toLowerCase())).slice(0, 8);
  const selectOpponent = (user) => { setOpponentId(user.id); setQuery(user.name); setListOpen(false); };
  const opponentKeyDown = (event) => {
    if (event.key === 'Escape') setListOpen(false);
    if (!choices.length) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault(); setListOpen(true);
      setHighlight((index) => (index + (event.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length);
    }
    if (event.key === 'Enter' && listOpen) { event.preventDefault(); selectOpponent(choices[highlight < 0 ? 0 : highlight]); }
  };
  const updateSet = (index, patch) => setSets((old) => old.map((set, i) => i === index ? { ...set, ...patch } : set));
  const submit = async (event) => {
    event.preventDefault(); setError('');
    if (!opponentId) { setError(T('error_select_opponent')); return; }
    if (sets.some((s) => s.reporter_points === '' || s.opponent_points === '')) { setError(T('error_incomplete_sets')); return; }
    setBusy(true);
    try {
      await request('/matches', { method: 'POST', body: {
        sport, opponent_id: opponentId,
        sets: sets.map((s) => ({ reporter_points: Number(s.reporter_points), opponent_points: Number(s.opponent_points) })),
      } });
      await onSaved(); notify(T('toast_logged')); onClose();
    } catch (error) { setError(translateApiError(lang, error.message)); } finally { setBusy(false); }
  };
  return <div className="modal-backdrop open" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="modal" role="dialog" aria-modal="true"><button className="modal-close" onClick={onClose} aria-label={T('modal_close')}>{T('modal_close')}</button>
      <h2>{T('modal_title')}</h2><form onSubmit={submit}>
        <label><span>{T('label_sport')}</span></label><div className="segmented sport-picker">{venue.enabled_sports.map((item) => <button type="button" key={item} className={item === sport ? 'active' : ''} onClick={() => setSport(item)}>{T(`sport_${item}`)}</button>)}</div>
        <label><span>{T('label_opponent')}</span><div className="combobox">
          <input value={query} onFocus={() => setListOpen(true)} onBlur={() => setTimeout(() => setListOpen(false), 150)} onKeyDown={opponentKeyDown} onChange={(e) => { setQuery(e.target.value); setOpponentId(null); setHighlight(-1); setListOpen(true); }} placeholder={T('opponent_search_placeholder')} autoComplete="off" role="combobox" aria-expanded={listOpen && !opponentId} />
          {listOpen && !opponentId && <div className="combobox-list" role="listbox">{choices.length ? choices.map((u, index) =>
            <div key={u.id} role="option" aria-selected={index === highlight} className={`combobox-item${index === highlight ? ' highlighted' : ''}`} onMouseDown={(e) => { e.preventDefault(); selectOpponent(u); }}>{u.name}</div>) : <div className="combobox-empty">{T('opponent_no_matches')}</div>}</div>}
        </div></label>
        <fieldset className="sets-fieldset"><legend>{T('label_sets')}</legend><div>
          {sets.map((set, i) => <div key={i} className="set-block">
            <div className="set-block-head"><span className="set-row-label">{T('set_number_label', { n: i + 1 })}</span>
              <button type="button" className="set-remove" disabled={sets.length === 1} onClick={() => setSets((old) => old.filter((_, index) => index !== i))} aria-label={T('btn_remove_set')}>×</button></div>
            {!set.exact && <div className="set-quick">
              <button type="button" className={`set-quick-btn${Number(set.reporter_points) > Number(set.opponent_points) && set.reporter_points !== '' ? ' active' : ''}`} onClick={() => updateSet(i, { reporter_points: 11, opponent_points: 7 })}>{me.name}</button>
              <button type="button" className={`set-quick-btn${Number(set.opponent_points) > Number(set.reporter_points) && set.opponent_points !== '' ? ' active' : ''}`} onClick={() => updateSet(i, { reporter_points: 7, opponent_points: 11 })}>{opponent?.name || T('label_opponent')}</button>
            </div>}
            <button type="button" className="set-exact-toggle" onClick={() => updateSet(i, { exact: !set.exact })}>{T(set.exact ? 'btn_use_quick_pick' : 'btn_enter_exact_score')}</button>
            {set.exact && <div className="set-exact"><input type="number" min="0" step="1" value={set.reporter_points} onChange={(e) => updateSet(i, { reporter_points: e.target.value })} /><span className="set-exact-dash">-</span>
              <input type="number" min="0" step="1" value={set.opponent_points} onChange={(e) => updateSet(i, { opponent_points: e.target.value })} /></div>}
          </div>)}
        </div><button type="button" className="btn btn-ghost btn-small" disabled={sets.length >= 5} onClick={() => setSets((old) => [...old, { reporter_points: '', opponent_points: '', exact: false }])}>{T('btn_add_set')}</button></fieldset>
        <p className="form-error">{error}</p><button className="btn btn-primary" type="submit" disabled={busy}>{T('btn_submit_match')}</button>
      </form>
    </div>
  </div>;
}
