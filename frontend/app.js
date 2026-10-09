const API_BASE = "";
const TOKEN_KEY = "rally_token";
const THEME_KEY = "rally_theme";
const LANG_KEY = "rally_lang";

const SPORTS = ["squash", "badminton", "table_tennis"];
const FEATURES = ["ladder", "matchmaking", "league"];

// Icons from Material Design Icons (Pictogrammers), Apache-2.0: https://github.com/Templarian/MaterialDesign
const SPORT_ICONS = {
  squash: `<svg class="sport-icon sport-icon-squash" viewBox="0 0 24 24"><path fill="currentColor" d="M18.5 16c1.4 0 2.5 1.1 2.5 2.5S19.9 21 18.5 21S16 19.9 16 18.5s1.1-2.5 2.5-2.5m-8-15C3 1 3 3.7 3 9.8c0 3.4 3.4 7.1 6 8.3V23h3v-4.9c2.6-1.2 6-4.9 6-8.3C18 3.6 18 1 10.5 1m4.9 3.2c.3.4.4 1 .5 1.8H15V3.8c.2.1.3.3.4.4m.6 5.6v.2h-1V7h1zM14 14h-3v-3h3zm-7 0v-3h3v3zM5 9.8V7h1v3H5zM7 7h3v3H7zm4-4c1.4 0 2.4.2 3 .3V6h-3zm-1 3H7V3.4c.6-.2 1.6-.4 3-.4zm1 4V7h3v3zM6 3.8V6h-.9c.1-.8.2-1.4.5-1.8zM5.2 11H6v1.7c-.3-.6-.6-1.1-.8-1.7M8 15h2v1.3l-.2-.1C9.2 16 8.6 15.5 8 15m3.2 1.3H11V15h2c-.6.5-1.2 1-1.8 1.3m3.8-3.6V11h.8c-.2.5-.5 1.1-.8 1.7"/></svg>`,
  badminton: `<svg class="sport-icon sport-icon-badminton" viewBox="0 0 24 24"><path fill="currentColor" d="M12.3 2c-.97.03-1.72.84-1.69 1.8c.01.24.06.47.16.7l.29.64c.04.13-.03.27-.17.31c-.09.05-.19 0-.26-.08l-.42-.55c-.33-.42-.83-.68-1.36-.69c-.97-.02-1.77.75-1.79 1.71c-.01.42.13.82.39 1.16l.42.5h.01c.08.13.05.29-.06.37c-.09.07-.21.07-.29 0L7 7.45c-.34-.26-.75-.4-1.16-.39c-.96.02-1.73.82-1.71 1.79c.01.53.27 1.03.69 1.36l.57.44c.11.1.11.26-.01.35a.23.23 0 0 1-.26.05h-.01l-.61-.28c-.23-.09-.46-.15-.7-.16c-.96-.03-1.77.73-1.8 1.7c0 .72.4 1.38 1.06 1.66l11.39 5.07l4.59-4.59l-5.07-11.39C13.69 2.39 13 1.97 12.3 2m.83 4.1c.42-.01.8.23.96.61l3.05 6.84l-3.95-3.94l-.93-2.11c-.3-.63.16-1.38.87-1.4M9.85 8.85c.27 0 .52.1.71.3l4.81 4.81c.4.38.41 1.01.03 1.41c-.4.4-1.02.41-1.44 0l-4.81-4.81a.987.987 0 0 1-.02-1.41c.19-.2.45-.3.72-.3m-2.72 3.32c.13 0 .27.04.37.09l2.13.94l3.94 3.94l-6.86-3.05c-1.02-.44-.68-1.95.42-1.92m13.15 3.87l-4.24 4.24l.85.85c.76.75 1.86 1.04 2.89.77a3.02 3.02 0 0 0 2.12-2.12c.27-1.03-.02-2.13-.77-2.89z"/></svg>`,
  table_tennis: `<svg class="sport-icon sport-icon-table_tennis" viewBox="0 0 24 24"><path fill="currentColor" d="M18.5 14c1.4 0 2.5 1.1 2.5 2.5S19.9 19 18.5 19S16 17.9 16 16.5s1.1-2.5 2.5-2.5M7 15s1 1 1 2v3.5c0 .8.7 1.5 1.5 1.5s1.5-.7 1.5-1.5V17c0-1 1-2 1-2zm1-1h3s5 0 5-5s-4-7-6.5-7S3 4 3 9s5 5 5 5"/></svg>`,
};

// ------------------------------------------------------------ i18n -----

const TRANSLATIONS = {
  en: {
    nav_dashboard: "Dashboard",
    nav_ladder: "Ladder",
    nav_league: "League",
    nav_history: "History",
    nav_settings: "Settings",
    theme_light: "Light",
    theme_dark: "Dark",
    brand_tagline: "A ladder for the venue",
    hero_title: "Squash. Badminton. Table tennis.",
    hero_lede: "Log a result, your opponent taps to confirm, ratings move. If nobody responds in 24 hours it confirms itself. If someone disputes it, nothing changes.",
    tab_login: "Log in",
    tab_join_venue: "Join a venue",
    tab_new_venue: "Register a venue",
    auth_switch_to_club: "Running a club? Log in or register your venue here.",
    auth_switch_to_players: "Just here to play? Player log in here.",
    label_email: "Email",
    label_password: "Password",
    label_name: "Name",
    label_venue: "Venue",
    label_venue_name: "Venue name",
    label_your_name: "Your name",
    label_phone: "Phone (optional)",
    phone_hint: "Only shown to a player once you both match, so you can actually reach them.",
    register_hint: "At least 8 characters.",
    btn_login: "Log in",
    btn_join_venue: "Join",
    btn_register_venue: "Create venue",
    venue_search_placeholder: "Search venues...",
    venue_no_matches: "No venues found.",
    error_select_venue: "Select a venue.",
    settings_eyebrow: "Venue admin",
    settings_sports_title: "Sports offered",
    settings_sports_sub: "Players can only log matches, join the ladder, or look for a game in sports you enable here.",
    settings_features_title: "Systems",
    settings_features_sub: "Turn off any of these to hide them from players entirely. Logging and confirming matches always works.",
    feature_ladder: "Ladder (Elo rating)",
    feature_matchmaking: "Matchmaking (swipe to find a game)",
    feature_league: "League seasons",
    toast_features_updated: "Systems updated.",
    toast_sports_updated: "Sports updated.",
    error_need_one_sport: "At least one sport must stay enabled.",
    choose_venue_hint: "That email is registered at more than one venue. Pick one:",
    label_address: "Address (optional)",
    btn_use_location: "Use my location",
    location_unsupported: "Geolocation isn't available in this browser.",
    location_locating: "Locating...",
    location_captured: "Location set: {lat}, {lng}",
    location_denied: "Couldn't get your location.",
    address_search_placeholder: "Start typing an address...",
    panel_needs_title: "Needs your response",
    panel_needs_sub: "Confirm or dispute within 24 hours, otherwise it confirms on its own.",
    panel_waiting_title: "Waiting on your opponent",
    panel_waiting_sub: "Matches you reported that have not been confirmed yet.",
    empty_needs: "Nothing waiting on you.",
    empty_waiting: "Nothing pending.",
    ladder_eyebrow: "Standings",
    ladder_title: "The ladder",
    history_eyebrow: "Past results",
    history_title: "Match history",
    filter_all_sports: "All sports",
    modal_title: "Log a match",
    modal_close: "Close",
    label_sport: "Sport",
    label_opponent: "Opponent",
    label_sets: "Sets",
    set_number_label: "Set {n}",
    btn_add_set: "Add set",
    btn_remove_set: "Remove set",
    btn_enter_exact_score: "Enter exact score",
    btn_use_quick_pick: "Use quick pick",
    error_incomplete_sets: "Pick a winner or enter a score for every set.",
    btn_submit_match: "Send for confirmation",
    sport_squash: "Squash",
    sport_badminton: "Badminton",
    sport_table_tennis: "Table tennis",
    status_pending: "Pending",
    status_confirmed: "Confirmed",
    status_auto_confirmed: "Auto-confirmed",
    status_voided: "Voided",
    greeting_morning: "Good morning",
    greeting_afternoon: "Good afternoon",
    greeting_evening: "Good evening",
    toast_welcome: "Welcome, {name}",
    toast_confirmed: "Match confirmed, ratings updated",
    toast_disputed: "Match disputed and voided",
    toast_logged: "Match logged, waiting on your opponent to confirm",
    btn_log_match: "Log match",
    btn_logout: "Log out",
    btn_confirm: "Confirm",
    btn_dispute: "Dispute",
    match_title_you_beat: "You beat {name}",
    match_title_beat_you: "{name} beat you",
    match_waiting_meta: "{countdown}, waiting on the other player",
    countdown_resolving: "resolving soon",
    countdown_hours: "auto-confirms in {h}h {m}m",
    countdown_minutes: "auto-confirms in {m}m",
    empty_ladder: "No players yet.",
    empty_history: "No matches yet.",
    you_suffix: " (you)",
    ladder_played: "{n} played",
    delta_no_change: "No rating change",
    delta_awaiting: "Awaiting confirmation",
    match_beat: "{winner} beat {loser}",
    time_just_now: "just now",
    request_failed: "Request failed ({status})",
    opponent_search_placeholder: "Search players...",
    opponent_no_matches: "No players found.",
    error_select_opponent: "Select an opponent.",
    nav_play: "Play",
    play_eyebrow: "Find a game",
    play_title: "Looking to play",
    availability_off: "Not looking to play",
    availability_on: "Looking to play, expires in {time}",
    btn_availability_on: "I'm looking to play",
    btn_availability_off: "Turn off",
    btn_browse: "Browse",
    toast_availability_on: "You're now looking to play {sport}. This expires in 24 hours unless you turn it off or match with someone.",
    toast_availability_off: "You're no longer looking to play {sport}.",
    swipe_empty: "No one else is looking to play right now. Check back later.",
    swipe_rating_diff: "{n} rating points from you",
    connections_title: "Your connections",
    connections_sub: "People you matched with. Reach out and go play.",
    empty_connections: "No connections yet.",
    connection_headline: "You matched with {name}!",
    connection_hint: "Reach out and go play a {sport} game.",
    toast_connected: "You matched with {name}!",
    league_eyebrow: "Groups & fixtures",
    league_title: "League",
    league_participation_title: "Play in the league",
    league_participation_off: "You are not signed up for the next season in this sport. No prior match is needed.",
    league_participation_on: "You are signed up for the next season in this sport. Changes do not affect a season already running.",
    btn_league_join: "I want to play the league",
    btn_league_leave: "Withdraw from next season",
    toast_league_joined: "You're signed up for the next league season.",
    toast_league_left: "You withdrew from the next league season.",
    league_no_season: "No league season is running for this sport right now.",
    league_standings_sub: "Sorted by league rating.",
    league_fixtures_title: "Your fixtures",
    league_format_note: "Best of {n} — first to {needed} sets wins.",
    league_other_groups_title: "Other groups",
    league_not_in_group: "You're not in a group this season.",
    league_group_label: "Group {name}",
    league_record: "{won}W {lost}L · {played} played",
    league_no_fixtures: "No fixtures.",
    league_no_other_groups: "No other groups.",
    fixture_status_scheduled: "Scheduled",
    fixture_status_played: "Played",
    fixture_status_walkover_a: "Walkover",
    fixture_status_walkover_b: "Walkover",
    fixture_status_walkover_both: "Double walkover",
    label_court_n: "Court {n}",
    btn_request_new_time: "Request new time",
    btn_decline: "Decline",
    btn_back_to_my_group: "Back to my group",
    reschedule_incoming: "{name} proposed a new time:",
    reschedule_pending_sent: "Waiting on your opponent to respond to your proposed times.",
    reschedule_modal_title: "Propose a new time",
    reschedule_modal_hint: "Pick up to 3 times. Your opponent accepts one or declines them all.",
    reschedule_no_slots: "No free slots in the remaining season window.",
    btn_propose_times: "Propose times",
    error_select_slot: "Pick at least one time.",
    toast_reschedule_proposed: "New times proposed.",
    toast_reschedule_accepted: "Time updated.",
    toast_reschedule_declined: "Request declined.",
    settings_scheduling_title: "Court scheduling",
    settings_scheduling_sub: "Used to lay out league fixtures across courts and opening hours.",
    label_open_time: "Opens",
    label_close_time: "Closes",
    label_slot_minutes: "Slot length (minutes)",
    btn_save_scheduling: "Save",
    toast_scheduling_updated: "Scheduling updated.",
    settings_league_title: "Start a league season",
    settings_league_sub: "Groups players signed up for this sport by rating (max 8 per group) and schedules an all-play-all fixture list.",
    label_season_ends: "Season ends",
    label_format_sets: "Format (best of)",
    btn_preview_season: "Preview",
    btn_start_season: "Start season",
    error_season_missing_fields: "Pick a sport and an end date.",
    season_preview_summary: "{eligible} signed-up players → {groups} group(s), {fixtures} fixtures.",
    season_preview_infeasible: "Not enough court time for {slots} slots. Widen opening hours, add courts, or push the end date out.",
    toast_season_started: "Season started.",
  },
  cs: {
    nav_dashboard: "Přehled",
    nav_ladder: "Žebříček",
    nav_league: "Liga",
    nav_history: "Historie",
    nav_settings: "Nastavení",
    theme_light: "Světlý",
    theme_dark: "Tmavý",
    brand_tagline: "Žebříček pro sportovní centrum",
    hero_title: "Squash. Badminton. Stolní tenis.",
    hero_lede: "Zapiš výsledek, soupeř ho jedním klepnutím potvrdí a žebříček se posune. Pokud do 24 hodin nikdo nezareaguje, potvrdí se sám. Pokud ho někdo rozporuje, nic se nezmění.",
    tab_login: "Přihlásit se",
    tab_join_venue: "Připojit se ke klubu",
    tab_new_venue: "Zaregistrovat klub",
    auth_switch_to_club: "Provozuješ klub? Přihlas se nebo ho zaregistruj tady.",
    auth_switch_to_players: "Jen chceš hrát? Přihlášení pro hráče tady.",
    label_email: "E-mail",
    label_password: "Heslo",
    label_name: "Jméno",
    label_venue: "Klub",
    label_venue_name: "Název klubu",
    label_your_name: "Tvoje jméno",
    label_phone: "Telefon (nepovinné)",
    phone_hint: "Zobrazí se hráči, jen když se spolu spojíte, ať se dá skutečně domluvit.",
    register_hint: "Alespoň 8 znaků.",
    btn_login: "Přihlásit se",
    btn_join_venue: "Připojit se",
    btn_register_venue: "Vytvořit klub",
    venue_search_placeholder: "Hledat kluby...",
    venue_no_matches: "Žádné kluby nenalezeny.",
    error_select_venue: "Vyber klub.",
    settings_eyebrow: "Správa klubu",
    settings_sports_title: "Nabízené sporty",
    settings_sports_sub: "Hráči mohou zapisovat zápasy, sledovat žebříček a hledat spoluhráče jen ve sportech, které tu povolíš.",
    settings_features_title: "Funkce",
    settings_features_sub: "Kteroukoli z nich můžeš hráčům úplně skrýt. Zapisování a potvrzování zápasů funguje vždy.",
    feature_ladder: "Žebříček (Elo hodnocení)",
    feature_matchmaking: "Hledání spoluhráče (swipe)",
    feature_league: "Ligové sezóny",
    toast_features_updated: "Funkce aktualizovány.",
    toast_sports_updated: "Sporty aktualizovány.",
    error_need_one_sport: "Aspoň jeden sport musí zůstat povolený.",
    choose_venue_hint: "Tento e-mail je registrovaný u více klubů. Vyber jeden:",
    label_address: "Adresa (nepovinné)",
    btn_use_location: "Použít moji polohu",
    location_unsupported: "Tento prohlížeč geolokaci nepodporuje.",
    location_locating: "Zjišťuji polohu...",
    location_captured: "Poloha nastavena: {lat}, {lng}",
    location_denied: "Polohu se nepodařilo zjistit.",
    address_search_placeholder: "Začni psát adresu...",
    panel_needs_title: "Čeká na tvou odpověď",
    panel_needs_sub: "Potvrď nebo rozporuj do 24 hodin, jinak se potvrdí automaticky.",
    panel_waiting_title: "Čeká na soupeře",
    panel_waiting_sub: "Zápasy, které jsi zapsal a soupeř je ještě nepotvrdil.",
    empty_needs: "Nic na tebe nečeká.",
    empty_waiting: "Nic nečeká na potvrzení.",
    ladder_eyebrow: "Pořadí",
    ladder_title: "Žebříček",
    history_eyebrow: "Odehrané zápasy",
    history_title: "Historie zápasů",
    filter_all_sports: "Všechny sporty",
    modal_title: "Zapsat zápas",
    modal_close: "Zavřít",
    label_sport: "Sport",
    label_opponent: "Soupeř",
    label_sets: "Sety",
    set_number_label: "Set {n}",
    btn_add_set: "Přidat set",
    btn_remove_set: "Odebrat set",
    btn_enter_exact_score: "Zadat přesné skóre",
    btn_use_quick_pick: "Použít rychlý výběr",
    error_incomplete_sets: "U každého setu vyber vítěze nebo zadej skóre.",
    btn_submit_match: "Odeslat k potvrzení",
    sport_squash: "Squash",
    sport_badminton: "Badminton",
    sport_table_tennis: "Stolní tenis",
    status_pending: "Čeká",
    status_confirmed: "Potvrzeno",
    status_auto_confirmed: "Potvrzeno automaticky",
    status_voided: "Zrušeno",
    greeting_morning: "Dobré ráno",
    greeting_afternoon: "Dobré odpoledne",
    greeting_evening: "Dobrý večer",
    toast_welcome: "Vítej, {name}",
    toast_confirmed: "Zápas potvrzen, hodnocení aktualizováno",
    toast_disputed: "Zápas rozporován a zrušen",
    toast_logged: "Zápas zapsán, čeká se na potvrzení soupeřem",
    btn_log_match: "Zapsat zápas",
    btn_logout: "Odhlásit se",
    btn_confirm: "Potvrdit",
    btn_dispute: "Rozporovat",
    match_title_you_beat: "Tvoje výhra nad {name}",
    match_title_beat_you: "Tvoje prohra s {name}",
    match_waiting_meta: "{countdown}, čeká se na soupeře",
    countdown_resolving: "brzy se vyřeší",
    countdown_hours: "automaticky potvrzeno za {h} h {m} min",
    countdown_minutes: "automaticky potvrzeno za {m} min",
    empty_ladder: "Zatím žádní hráči.",
    empty_history: "Zatím žádné zápasy.",
    you_suffix: " (ty)",
    ladder_played: "{n} zápasů",
    delta_no_change: "Hodnocení beze změny",
    delta_awaiting: "Čeká na potvrzení",
    match_beat: "{winner} porazil/a {loser}",
    time_just_now: "právě teď",
    request_failed: "Požadavek selhal ({status})",
    opponent_search_placeholder: "Hledat hráče...",
    opponent_no_matches: "Žádní hráči nenalezeni.",
    error_select_opponent: "Vyber soupeře.",
    nav_play: "Hrát",
    play_eyebrow: "Najít hru",
    play_title: "Chci si zahrát",
    availability_off: "Nehledáš hru",
    availability_on: "Hledáš hru, končí za {time}",
    btn_availability_on: "Chci hrát",
    btn_availability_off: "Vypnout",
    btn_browse: "Procházet",
    toast_availability_on: "Teď hledáš spoluhráče na {sport}. Vyprší za 24 hodin, pokud to nevypneš nebo se s někým nespojíš.",
    toast_availability_off: "Už nehledáš spoluhráče na {sport}.",
    swipe_empty: "Nikdo další teď nehledá hru. Zkus to později.",
    swipe_rating_diff: "{n} bodů hodnocení od tebe",
    connections_title: "Tvoje spojení",
    connections_sub: "Lidé, se kterými ses spojil/a. Ozvi se jim a jděte hrát.",
    empty_connections: "Zatím žádná spojení.",
    connection_headline: "Spojil/a ses s {name}!",
    connection_hint: "Ozvi se a jděte si zahrát {sport}.",
    toast_connected: "Spojil/a ses s {name}!",
    league_eyebrow: "Skupiny a zápasy",
    league_title: "Liga",
    league_participation_title: "Účast v lize",
    league_participation_off: "Na příští sezónu v tomto sportu nejsi přihlášený/á. Předchozí zápas není potřeba.",
    league_participation_on: "Na příští sezónu v tomto sportu jsi přihlášený/á. Změna neovlivní už běžící sezónu.",
    btn_league_join: "Chci hrát ligu",
    btn_league_leave: "Odhlásit se z příští sezóny",
    toast_league_joined: "Jsi přihlášený/á do příští ligové sezóny.",
    toast_league_left: "Odhlásil/a ses z příští ligové sezóny.",
    league_no_season: "Pro tento sport aktuálně neběží žádná liga.",
    league_standings_sub: "Seřazeno podle ligového hodnocení.",
    league_fixtures_title: "Tvoje zápasy",
    league_format_note: "Na {n} setů — vítězí ten, kdo první získá {needed} vyhraných setů.",
    league_other_groups_title: "Ostatní skupiny",
    league_not_in_group: "V této sezóně nejsi v žádné skupině.",
    league_group_label: "Skupina {name}",
    league_record: "{won}V {lost}P · {played} odehráno",
    league_no_fixtures: "Žádné zápasy.",
    league_no_other_groups: "Žádné další skupiny.",
    fixture_status_scheduled: "Naplánováno",
    fixture_status_played: "Odehráno",
    fixture_status_walkover_a: "Kontumace",
    fixture_status_walkover_b: "Kontumace",
    fixture_status_walkover_both: "Oboustranná kontumace",
    label_court_n: "Kurt {n}",
    btn_request_new_time: "Navrhnout jiný čas",
    btn_decline: "Odmítnout",
    btn_back_to_my_group: "Zpět na moji skupinu",
    reschedule_incoming: "{name} navrhl/a nový čas:",
    reschedule_pending_sent: "Čeká se, až soupeř zareaguje na navržené časy.",
    reschedule_modal_title: "Navrhnout nový čas",
    reschedule_modal_hint: "Vyber až 3 časy. Soupeř jeden přijme, nebo všechny odmítne.",
    reschedule_no_slots: "Ve zbytku sezóny nejsou žádné volné termíny.",
    btn_propose_times: "Navrhnout časy",
    error_select_slot: "Vyber alespoň jeden čas.",
    toast_reschedule_proposed: "Nové časy navrženy.",
    toast_reschedule_accepted: "Čas aktualizován.",
    toast_reschedule_declined: "Žádost odmítnuta.",
    settings_scheduling_title: "Rozvrh kurtů",
    settings_scheduling_sub: "Používá se pro rozvržení ligových zápasů na kurty a otevírací dobu.",
    label_open_time: "Otevírá",
    label_close_time: "Zavírá",
    label_slot_minutes: "Délka termínu (minuty)",
    btn_save_scheduling: "Uložit",
    toast_scheduling_updated: "Rozvrh aktualizován.",
    settings_league_title: "Zahájit ligovou sezónu",
    settings_league_sub: "Rozdělí přihlášené hráče tohoto sportu podle hodnocení do skupin (max. 8 na skupinu) a naplánuje zápasy každý s každým.",
    label_season_ends: "Konec sezóny",
    label_format_sets: "Formát (na kolik vítězných setů)",
    btn_preview_season: "Náhled",
    btn_start_season: "Zahájit sezónu",
    error_season_missing_fields: "Vyber sport a datum konce.",
    season_preview_summary: "{eligible} přihlášených hráčů → {groups} skupina/y, {fixtures} zápasů.",
    season_preview_infeasible: "Nedostatek času na kurtech pro {slots} termínů. Rozšiř otevírací dobu, přidej kurty, nebo posuň konec sezóny.",
    toast_season_started: "Sezóna zahájena.",
  },
};

const ERROR_TRANSLATIONS_CS = {
  "Missing or malformed Authorization header": "Chybí nebo je poškozená hlavička Authorization",
  "Invalid token": "Neplatný token",
  "Token expired": "Token vypršel",
  "Email already registered": "Tento e-mail je již zaregistrován",
  "Invalid email or password": "Neplatný e-mail nebo heslo",
  "User not found": "Uživatel nenalezen",
  "Cannot log a match against yourself": "Nelze zapsat zápas sám proti sobě",
  "Opponent not found": "Soupeř nenalezen",
  "Match not found": "Zápas nenalezen",
  "Only the opponent can respond to this match": "Na tento zápas může reagovat pouze soupeř",
  "A set cannot end in a tie": "Set nemůže skončit nerozhodně",
  "Sets are tied, add a deciding set": "Sety jsou nerozhodné, přidej rozhodující set",
  "Cannot swipe on yourself": "Nemůžeš swipovat sám na sebe",
  "Mark yourself as looking to play before browsing candidates": "Nejdřív se označ, že chceš hrát",
  "Mark yourself as looking to play before swiping": "Nejdřív se označ, že chceš hrát",
  "This player is no longer looking to play": "Tento hráč už nehledá hru",
  "Venue not found": "Klub nenalezen",
  "Only a venue admin can change this": "Toto může změnit jen admin klubu",
  "Sport not offered at this venue": "Tento klub tento sport nenabízí",
  "This feature isn't enabled at this venue": "Tato funkce není v tomto klubu zapnutá",
  "You've already registered at this venue": "U tohoto klubu už jsi zaregistrovaný/á",
  "A venue with this name already exists": "Klub s tímto názvem už existuje",
  "A league season is already active for this sport": "Pro tento sport už běží aktivní liga",
  "Need at least 2 players signed up for league to start a season": "Pro zahájení sezóny musí být přihlášení alespoň 2 hráči",
  "ends_at must be in the future": "Konec sezóny musí být v budoucnosti",
  "Invalid ends_at": "Neplatné datum konce sezóny",
  "Group not found": "Skupina nenalezena",
  "Season not found": "Sezóna nenalezena",
  "Fixture not found": "Zápas žebříčku nenalezen",
  "Only a fixture participant can request a reschedule": "Přesun může navrhnout jen účastník zápasu",
  "A reschedule request is already pending for this fixture": "Pro tento zápas už čeká žádost o přesun",
  "Reschedule request not found": "Žádost o přesun nenalezena",
  "Only the other player can respond to this request": "Na tuto žádost může reagovat jen druhý hráč",
  "accepted_slot must be one of the proposed slots": "Vybraný čas musí být jeden z navržených",
  "Court count must be at least 1": "Počet kurtů musí být alespoň 1",
};

const MATCH_ALREADY_RE = /^Match is already (\w+), no longer awaiting response$/;
const MATCH_STATUS_CS = {
  confirmed: "potvrzený",
  auto_confirmed: "automaticky potvrzený",
  voided: "zrušený",
};

const FIXTURE_ALREADY_RE = /^Fixture is already (\w+)$/;
const SEASON_ALREADY_RE = /^Season is already (\w+)$/;
const RESCHEDULE_ALREADY_RE = /^Reschedule request is already (\w+)$/;
const LEAGUE_FORMAT_RE = /^This league season is best of (\d+): report sets until one side reaches (\d+) set wins$/;
const LEAGUE_CAPACITY_RE = /^Not enough court time in the season window for (\d+) fixtures \((\d+) slots available\)\. Widen opening hours, add courts, or extend the end date\.$/;
const LEAGUE_STATUS_CS = {
  played: "odehraný", walkover_a: "kontumovaný", walkover_b: "kontumovaný", walkover_both: "oboustranně kontumovaný",
  finished: "ukončená", accepted: "přijatá", declined: "zamítnutá",
};

function translateApiError(message) {
  if (state.lang !== "cs") return message;
  const already = message.match(MATCH_ALREADY_RE);
  if (already) {
    const status = MATCH_STATUS_CS[already[1]] || already[1];
    return `Zápas je už ${status}, na odpověď už nečeká`;
  }
  const fixtureAlready = message.match(FIXTURE_ALREADY_RE);
  if (fixtureAlready) return `Tento zápas žebříčku je už ${LEAGUE_STATUS_CS[fixtureAlready[1]] || fixtureAlready[1]}`;
  const seasonAlready = message.match(SEASON_ALREADY_RE);
  if (seasonAlready) return `Sezóna je už ${LEAGUE_STATUS_CS[seasonAlready[1]] || seasonAlready[1]}`;
  const rescheduleAlready = message.match(RESCHEDULE_ALREADY_RE);
  if (rescheduleAlready) return `Žádost o přesun je už ${LEAGUE_STATUS_CS[rescheduleAlready[1]] || rescheduleAlready[1]}`;
  const leagueFormat = message.match(LEAGUE_FORMAT_RE);
  if (leagueFormat) return `Tato liga se hraje na ${leagueFormat[1]} setů: zapisuj sety, dokud jedna strana nedosáhne ${leagueFormat[2]} vyhraných setů`;
  const leagueCapacity = message.match(LEAGUE_CAPACITY_RE);
  if (leagueCapacity) {
    return `Na sezónu není dost času na kurtech pro ${leagueCapacity[1]} zápasů (k dispozici je ${leagueCapacity[2]} termínů). ` +
      "Rozšiř otevírací dobu, přidej kurty, nebo posuň konec sezóny.";
  }
  return ERROR_TRANSLATIONS_CS[message] || message;
}

function t(key, vars) {
  const dict = TRANSLATIONS[state.lang] || TRANSLATIONS.en;
  let str = dict[key] || TRANSLATIONS.en[key] || key;
  if (vars) {
    Object.keys(vars).forEach((k) => {
      str = str.replace(`{${k}}`, vars[k]);
    });
  }
  return str;
}

function czechPlural(n, one, few, many) {
  if (n === 1) return one;
  if (n >= 2 && n <= 4) return few;
  return many;
}

function matchesPlayedLabel(n) {
  if (state.lang === "cs") {
    return `${n} ${czechPlural(n, "odehraný zápas", "odehrané zápasy", "odehraných zápasů")}`;
  }
  return `${n} match${n === 1 ? "" : "es"} played`;
}

function applyStaticTranslations() {
  document.documentElement.lang = state.lang;
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    el.textContent = t(el.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    el.placeholder = t(el.dataset.i18nPlaceholder);
  });
}

function detectInitialLang() {
  const saved = localStorage.getItem(LANG_KEY);
  if (saved === "en" || saved === "cs") return saved;
  return navigator.language && navigator.language.toLowerCase().startsWith("cs") ? "cs" : "en";
}

const state = {
  token: localStorage.getItem(TOKEN_KEY) || null,
  me: null,
  usersById: new Map(),
  view: "auth-players",
  ladderSport: "squash",
  historySport: "",
  lang: detectInitialLang(),
  availability: new Map(), // sport -> expires_at
  swipeSport: null,
  swipeCandidates: [],
  venue: null,
  leagueSport: "squash",
  leagueParticipation: null, // sports opted into for future seasons
  league: null, // current LeagueCurrentOut payload for leagueSport
  leagueViewingGroupId: null, // when browsing a group other than your own
  leagueRescheduleFixtureId: null, // fixture currently open in the reschedule modal
};

// ---------------------------------------------------------------- api ----

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth && state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const res = await fetch(API_BASE + path, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = null;
  try {
    data = await res.json();
  } catch (e) {
    data = null;
  }
  if (!res.ok) {
    const message = (data && typeof data.detail === "string" && data.detail) || t("request_failed", { status: res.status });
    throw new Error(message);
  }
  return data;
}

// -------------------------------------------------------------- toast ----

function toast(message, type = "info") {
  const stack = document.getElementById("toast-stack");
  const el = document.createElement("div");
  el.className = "toast" + (type === "error" ? " toast-error" : "");
  el.textContent = message;
  stack.appendChild(el);
  requestAnimationFrame(() => el.classList.add("in"));
  setTimeout(() => {
    el.classList.remove("in");
    setTimeout(() => el.remove(), 400);
  }, 3200);
}

// ------------------------------------------------------------ reveal -----

let revealObserver = null;

function initRevealObserver() {
  revealObserver = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("in-view");
          revealObserver.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.12, rootMargin: "0px 0px -40px 0px" }
  );
  observeReveals();
}

function observeReveals(root = document) {
  root.querySelectorAll(".reveal:not(.in-view)").forEach((el) => revealObserver.observe(el));
}

// -------------------------------------------------------------- theme ----

function currentEffectiveTheme() {
  const explicit = document.documentElement.getAttribute("data-theme");
  if (explicit) return explicit;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function applyTheme(theme) {
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem(THEME_KEY, theme);
  updateThemeIcon();
}

function updateThemeIcon() {
  const effective = currentEffectiveTheme();
  document.querySelectorAll(".theme-switch-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.themeChoice === effective);
  });
}

function wireThemeToggle() {
  updateThemeIcon();
  document.querySelectorAll(".theme-switch-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.themeChoice));
  });
}

// --------------------------------------------------------------- lang ----

function setLang(lang) {
  state.lang = lang;
  localStorage.setItem(LANG_KEY, lang);
  applyStaticTranslations();
  updateLangSwitch();
  renderTopbar();
  if (state.view === "dashboard") loadDashboard();
  if (state.view === "play") loadPlayView();
  if (state.view === "ladder") loadLadder(state.ladderSport);
  if (state.view === "league") loadLeagueView();
  if (state.view === "history") loadHistory(state.historySport);
  if (state.view === "settings") loadSettingsView();
}

function updateLangSwitch() {
  const select = document.getElementById("lang-select");
  if (select) select.value = state.lang;
}

function wireLangSwitch() {
  updateLangSwitch();
  document.getElementById("lang-select").addEventListener("change", (e) => setLang(e.target.value));
}

// ------------------------------------------------------- sport buttons --

function decorateSportButtons() {
  document.querySelectorAll("[data-sport]").forEach((btn) => {
    const sport = btn.dataset.sport;
    if (!sport || !SPORT_ICONS[sport] || btn.querySelector(".sport-icon")) return;
    btn.insertAdjacentHTML("afterbegin", SPORT_ICONS[sport]);
  });
}

function wireSportPicker() {
  document.getElementById("sport-picker").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    document.querySelectorAll("#sport-picker button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  });
}

function renderSportPicker(activeSport) {
  const box = document.getElementById("sport-picker");
  const active = activeSport || state.venue.enabled_sports[0];
  box.innerHTML = state.venue.enabled_sports
    .map((sport) => `<button type="button" class="${sport === active ? "active" : ""}" data-sport="${sport}"><span data-i18n="sport_${sport}">${t("sport_" + sport)}</span></button>`)
    .join("");
  decorateSportButtons();
}

function renderVenueSportTabs() {
  const ladderBox = document.getElementById("ladder-tabs");
  ladderBox.innerHTML = state.venue.enabled_sports
    .map((sport, i) => `<button class="sport-tab${i === 0 ? " active" : ""}" data-sport="${sport}"><span data-i18n="sport_${sport}">${t("sport_" + sport)}</span></button>`)
    .join("");
  state.ladderSport = state.venue.enabled_sports[0] || "";

  const leagueBox = document.getElementById("league-tabs");
  leagueBox.innerHTML = state.venue.enabled_sports
    .map((sport, i) => `<button class="sport-tab${i === 0 ? " active" : ""}" data-sport="${sport}"><span data-i18n="sport_${sport}">${t("sport_" + sport)}</span></button>`)
    .join("");
  state.leagueSport = state.venue.enabled_sports[0] || "";

  const historyBox = document.getElementById("history-filters");
  historyBox.innerHTML =
    `<button class="sport-tab active" data-sport=""><span data-i18n="filter_all_sports">${t("filter_all_sports")}</span></button>` +
    state.venue.enabled_sports
      .map((sport) => `<button class="sport-tab" data-sport="${sport}"><span data-i18n="sport_${sport}">${t("sport_" + sport)}</span></button>`)
      .join("");
  state.historySport = "";

  decorateSportButtons();
}

// -------------------------------------------------------------- time -----

function formatWhen(iso) {
  const d = new Date(iso);
  const diffMs = Date.now() - d.getTime();
  const mins = Math.round(diffMs / 60000);
  const cs = state.lang === "cs";
  if (mins < 1) return t("time_just_now");
  if (mins < 60) return cs ? (mins === 1 ? "před minutou" : `před ${mins} minutami`) : `${mins}m ago`;
  const hours = Math.round(mins / 60);
  if (hours < 24) return cs ? (hours === 1 ? "před hodinou" : `před ${hours} hodinami`) : `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 30) return cs ? (days === 1 ? "před dnem" : `před ${days} dny`) : `${days}d ago`;
  return d.toLocaleDateString(cs ? "cs-CZ" : "en-US", { year: "numeric", month: "short", day: "numeric" });
}

function formatCountdown(deadlineIso) {
  const diffMs = new Date(deadlineIso).getTime() - Date.now();
  if (diffMs <= 0) return t("countdown_resolving");
  const hours = Math.floor(diffMs / 3600000);
  const mins = Math.floor((diffMs % 3600000) / 60000);
  if (hours >= 1) return t("countdown_hours", { h: hours, m: mins });
  return t("countdown_minutes", { m: mins });
}

// ------------------------------------------------------------- number ---

function animateNumber(el, from, to, duration = 800) {
  const start = performance.now();
  const diff = to - from;
  function tick(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    el.textContent = Math.round(from + diff * eased);
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

// -------------------------------------------------------------- views ---

function setView(name) {
  state.view = name;
  document.querySelectorAll(".view").forEach((v) => (v.hidden = true));
  const el = document.getElementById(`view-${name}`);
  if (el) el.hidden = false;
  document.querySelectorAll("#nav-authed a").forEach((a) => {
    a.classList.toggle("active", a.dataset.view === name);
  });
  observeReveals();
  if (name === "dashboard") loadDashboard();
  if (name === "play") loadPlayView();
  if (name === "ladder") loadLadder(state.ladderSport);
  if (name === "league") loadLeagueView();
  if (name === "history") loadHistory(state.historySport);
  if (name === "settings") loadSettingsView();
}

function routeFromHash() {
  const hash = (location.hash || "#dashboard").replace("#", "");
  if (!state.me) {
    setView(hash === "auth-club" ? "auth-club" : "auth-players");
    return;
  }
  const valid = ["dashboard", "play", "ladder", "league", "history", "settings"].includes(hash) ? hash : "dashboard";
  if (valid === "settings" && state.me.role !== "admin") {
    setView("dashboard");
    return;
  }
  const featureByView = { play: "matchmaking", ladder: "ladder", league: "league" };
  if (featureByView[valid] && !state.venue.enabled_features.includes(featureByView[valid])) {
    setView("dashboard");
    return;
  }
  setView(valid);
}

window.addEventListener("hashchange", routeFromHash);

// -------------------------------------------------------------- topbar --

function renderTopbar() {
  const nav = document.getElementById("nav-authed");
  const actions = document.getElementById("topbar-actions");
  if (state.me) {
    nav.hidden = false;
    actions.innerHTML = `
      <button class="btn btn-primary btn-small" id="btn-log-match">${t("btn_log_match")}</button>
      <span class="user-chip">${escapeHtml(state.me.name)}</span>
      <button class="btn btn-ghost btn-small" id="btn-logout">${t("btn_logout")}</button>
    `;
    document.getElementById("btn-log-match").addEventListener("click", () => openMatchModal());
    document.getElementById("btn-logout").addEventListener("click", logout);
  } else {
    nav.hidden = true;
    actions.innerHTML = "";
  }
}

function escapeHtml(str) {
  return String(str).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

// --------------------------------------------------------------- auth ---

async function bootstrap() {
  initRevealObserver();
  applyStaticTranslations();
  wireThemeToggle();
  wireLangSwitch();
  decorateSportButtons();
  wireAuthForms();
  wireTabSwitcher();
  wireVenueCombobox();
  wireLocationButton();
  wireAddressCombobox();
  wireModal();
  wireSportPicker();
  wireLadderTabs();
  wireHistoryFilters();
  wireSwipeButtons();
  wireConnectionModal();
  wireLeagueTabs();
  wireLeagueFixtureActions();
  wireLeagueOtherGroups();
  wireRescheduleModal();
  wireSchedulingForm();
  wireLeagueSeasonForm();

  if (state.token) {
    try {
      state.me = await api("/users/me");
      await loadVenue();
      await loadUsers();
      renderTopbar();
      routeFromHash();
      return;
    } catch (e) {
      localStorage.removeItem(TOKEN_KEY);
      state.token = null;
    }
  }
  renderTopbar();
  routeFromHash();
}

function wireTabSwitcher() {
  document.querySelectorAll(".tabs").forEach((tabGroup) => {
    const card = tabGroup.closest(".auth-card");
    tabGroup.querySelectorAll(".tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        tabGroup.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        card.querySelectorAll(".auth-form").forEach((form) => {
          form.hidden = form.id !== `form-${btn.dataset.tab}`;
        });
      });
    });
  });
}

let pendingLoginCredentials = null;
let pendingLoginContext = null;

function renderLoginVenueChoice(venues, choiceId) {
  const box = document.getElementById(choiceId);
  box.innerHTML =
    `<p class="form-hint">${t("choose_venue_hint")}</p>` +
    venues.map((v) => `<button type="button" class="btn btn-ghost btn-small" data-venue-id="${v.id}">${escapeHtml(v.name)}</button>`).join("");
  box.querySelectorAll("button[data-venue-id]").forEach((btn) => {
    btn.addEventListener("click", () => finishLoginWithVenue(Number(btn.dataset.venueId)));
  });
  box.hidden = false;
}

function hideLoginVenueChoice(choiceId) {
  const box = document.getElementById(choiceId);
  box.hidden = true;
  box.innerHTML = "";
  pendingLoginCredentials = null;
  pendingLoginContext = null;
}

async function finishLoginWithVenue(venueId) {
  const { errorId, choiceId } = pendingLoginContext;
  const errEl = document.getElementById(errorId);
  errEl.textContent = "";
  try {
    const data = await api("/auth/login", {
      method: "POST",
      auth: false,
      body: { ...pendingLoginCredentials, venue_id: venueId },
    });
    hideLoginVenueChoice(choiceId);
    await afterLogin(data.token);
  } catch (err) {
    errEl.textContent = translateApiError(err.message);
  }
}

function wireLoginForm(formId, errorId, choiceId) {
  document.getElementById(formId).addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById(errorId);
    errEl.textContent = "";
    const fd = new FormData(e.target);
    const email = fd.get("email");
    const password = fd.get("password");
    try {
      const data = await api("/auth/login", { method: "POST", auth: false, body: { email, password } });
      if (data.choose_venue) {
        pendingLoginCredentials = { email, password };
        pendingLoginContext = { errorId, choiceId };
        renderLoginVenueChoice(data.venues, choiceId);
        return;
      }
      hideLoginVenueChoice(choiceId);
      await afterLogin(data.token);
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
    }
  });
}

function wireAuthForms() {
  wireLoginForm("form-login-players", "login-error-players", "login-venue-choice-players");
  wireLoginForm("form-login-club", "login-error-club", "login-venue-choice-club");

  document.getElementById("form-join").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("join-error");
    errEl.textContent = "";
    const venueId = document.getElementById("venue-id").value;
    if (!venueId) {
      errEl.textContent = t("error_select_venue");
      return;
    }
    const fd = new FormData(e.target);
    try {
      await api("/auth/register", {
        method: "POST",
        auth: false,
        body: {
          venue_id: Number(venueId),
          name: fd.get("name"),
          email: fd.get("email"),
          password: fd.get("password"),
          phone: fd.get("phone") || null,
        },
      });
      const data = await api("/auth/login", {
        method: "POST",
        auth: false,
        body: { email: fd.get("email"), password: fd.get("password") },
      });
      await afterLogin(data.token);
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
    }
  });

  document.getElementById("form-newvenue").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("newvenue-error");
    errEl.textContent = "";
    const fd = new FormData(e.target);
    try {
      const lat = fd.get("latitude");
      const lng = fd.get("longitude");
      const data = await api("/venues/register", {
        method: "POST",
        auth: false,
        body: {
          venue_name: fd.get("venue_name"),
          name: fd.get("name"),
          email: fd.get("email"),
          password: fd.get("password"),
          phone: fd.get("phone") || null,
          address: fd.get("address") || null,
          latitude: lat ? Number(lat) : null,
          longitude: lng ? Number(lng) : null,
        },
      });
      await afterLogin(data.token);
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
    }
  });
}

async function afterLogin(token) {
  state.token = token;
  localStorage.setItem(TOKEN_KEY, token);
  state.me = await api("/users/me");
  await loadVenue();
  await loadUsers();
  renderTopbar();
  toast(t("toast_welcome", { name: state.me.name }));
  location.hash = "#dashboard";
  routeFromHash();
}

async function loadVenue() {
  state.venue = await api("/venue");
  document.getElementById("nav-settings-link").hidden = state.me.role !== "admin";
  document.querySelectorAll("#nav-authed a[data-feature]").forEach((a) => {
    a.hidden = !state.venue.enabled_features.includes(a.dataset.feature);
  });
  renderVenueSportTabs();
}

function logout() {
  state.token = null;
  state.me = null;
  localStorage.removeItem(TOKEN_KEY);
  renderTopbar();
  routeFromHash();
}

async function loadUsers() {
  const users = await api("/users");
  state.usersById = new Map(users.map((u) => [u.id, u]));
}

// ---------------------------------------------------------- dashboard ---

async function loadDashboard() {
  document.getElementById("dash-name").textContent = state.me.name;
  const hour = new Date().getHours();
  const greetingKey = hour < 12 ? "greeting_morning" : hour < 18 ? "greeting_afternoon" : "greeting_evening";
  document.getElementById("dash-greeting").textContent = t(greetingKey);

  renderRatingCards();

  const matches = await api(`/matches?user_id=${state.me.id}`);
  const needsResponse = matches.filter((m) => m.status === "pending" && m.opponent_id === state.me.id);
  const waiting = matches.filter((m) => m.status === "pending" && m.reporter_id === state.me.id);

  renderNeedsResponse(needsResponse);
  renderWaiting(waiting);
  observeReveals();
}

function renderRatingCards() {
  const container = document.getElementById("rating-cards");
  if (!state.venue.enabled_features.includes("ladder")) {
    container.hidden = true;
    container.innerHTML = "";
    return;
  }
  container.hidden = false;
  const existing = new Map(
    [...container.children].map((el) => [el.dataset.sport, parseFloat(el.querySelector(".rating-number").textContent) || 1500])
  );
  container.innerHTML = state.venue.enabled_sports.map((sport, i) => {
    const r = state.me.ratings.find((x) => x.sport === sport) || { rating: 1500, matches_played: 0 };
    return `
      <div class="rating-card reveal reveal-stagger" style="--stagger-index:${i};--sport-color:var(--sport-${sport})" data-sport="${sport}">
        <p class="sport-name">${SPORT_ICONS[sport]}${t("sport_" + sport)}</p>
        <div class="rating-number">${Math.round(r.rating)}</div>
        <p class="rating-meta">${matchesPlayedLabel(r.matches_played)}</p>
      </div>
    `;
  }).join("");
  observeReveals();
  container.querySelectorAll(".rating-card").forEach((card) => {
    const sport = card.dataset.sport;
    const r = state.me.ratings.find((x) => x.sport === sport) || { rating: 1500 };
    const from = existing.get(sport) ?? 1500;
    animateNumber(card.querySelector(".rating-number"), from, Math.round(r.rating));
  });
}

function formatScoreline(sets, firstIsReporter) {
  return sets
    .map((s) => (firstIsReporter ? `${s.reporter_points}-${s.opponent_points}` : `${s.opponent_points}-${s.reporter_points}`))
    .join(", ");
}

function matchTitle(m, perspective) {
  const reporter = state.usersById.get(m.reporter_id);
  const opponent = state.usersById.get(m.opponent_id);
  const reporterName = reporter ? reporter.name : `Player #${m.reporter_id}`;
  const opponentName = opponent ? opponent.name : `Player #${m.opponent_id}`;

  const iAmWinner = m.winner_id === state.me.id;
  const otherName = perspective === "responder" ? reporterName : opponentName;
  return iAmWinner ? t("match_title_you_beat", { name: otherName }) : t("match_title_beat_you", { name: otherName });
}

function renderNeedsResponse(matches) {
  const el = document.getElementById("list-needs-response");
  if (!matches.length) {
    el.innerHTML = `<p class="empty">${t("empty_needs")}</p>`;
    return;
  }
  el.innerHTML = matches
    .map((m, i) => {
      const title = matchTitle(m, "responder");
      return `
        <div class="match-card reveal reveal-stagger" style="--stagger-index:${i}">
          <div class="match-card-top">
            <span class="match-title">${title}</span>
            <span class="badge badge-sport-${m.sport}">${SPORT_ICONS[m.sport]}${t("sport_" + m.sport)}</span>
          </div>
          <p class="scoreline">${formatScoreline(m.sets, false)}</p>
          <p class="match-meta">${formatCountdown(m.confirm_deadline)}</p>
          <div class="match-actions">
            <button class="btn btn-confirm btn-small" data-action="confirm" data-id="${m.id}">${t("btn_confirm")}</button>
            <button class="btn btn-dispute btn-small" data-action="dispute" data-id="${m.id}">${t("btn_dispute")}</button>
          </div>
        </div>
      `;
    })
    .join("");
  el.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => respondToMatch(btn.dataset.id, btn.dataset.action, btn));
  });
  observeReveals();
}

function renderWaiting(matches) {
  const el = document.getElementById("list-waiting");
  if (!matches.length) {
    el.innerHTML = `<p class="empty">${t("empty_waiting")}</p>`;
    return;
  }
  el.innerHTML = matches
    .map((m, i) => {
      const title = matchTitle(m, "reporter");
      return `
        <div class="match-card reveal reveal-stagger" style="--stagger-index:${i}">
          <div class="match-card-top">
            <span class="match-title">${title}</span>
            <span class="badge badge-sport-${m.sport}">${SPORT_ICONS[m.sport]}${t("sport_" + m.sport)}</span>
          </div>
          <p class="scoreline">${formatScoreline(m.sets, true)}</p>
          <p class="match-meta">${t("match_waiting_meta", { countdown: formatCountdown(m.confirm_deadline) })}</p>
        </div>
      `;
    })
    .join("");
  observeReveals();
}

async function respondToMatch(id, action, btn) {
  btn.disabled = true;
  const sibling = btn.parentElement.querySelectorAll("button");
  sibling.forEach((b) => (b.disabled = true));
  try {
    await api(`/matches/${id}/${action}`, { method: "POST" });
    toast(action === "confirm" ? t("toast_confirmed") : t("toast_disputed"));
    state.me = await api("/users/me");
    renderTopbar();
    loadDashboard();
  } catch (err) {
    toast(translateApiError(err.message), "error");
    sibling.forEach((b) => (b.disabled = false));
  }
}

// -------------------------------------------------------------- ladder --

function wireLadderTabs() {
  document.getElementById("ladder-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".sport-tab");
    if (!btn) return;
    document.querySelectorAll("#ladder-tabs .sport-tab").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.ladderSport = btn.dataset.sport;
    loadLadder(state.ladderSport);
  });
}

async function loadLadder(sport) {
  const rows = await api(`/ladder/${sport}`);
  const el = document.getElementById("ladder-list");
  if (!rows.length) {
    el.innerHTML = `<p class="empty">${t("empty_ladder")}</p>`;
    return;
  }
  el.innerHTML = rows
    .map(
      (r, i) => `
      <div class="ladder-row reveal reveal-stagger" style="--stagger-index:${i}">
        <div class="ladder-rank">${r.rank}</div>
        <div class="ladder-name">${escapeHtml(r.name)}${r.user_id === state.me?.id ? t("you_suffix") : ""}</div>
        <div class="ladder-rating">${Math.round(r.rating)}</div>
        <div class="ladder-played">${t("ladder_played", { n: r.matches_played })}</div>
      </div>
    `
    )
    .join("");
  observeReveals();
}

// --------------------------------------------------------------- league --

function wireLeagueTabs() {
  document.getElementById("league-tabs").addEventListener("click", (e) => {
    const btn = e.target.closest(".sport-tab");
    if (!btn) return;
    document.querySelectorAll("#league-tabs .sport-tab").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.leagueSport = btn.dataset.sport;
    loadLeagueView();
  });
  document.getElementById("btn-league-participation").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    const sport = state.leagueSport;
    const joined = state.leagueParticipation.includes(sport);
    btn.disabled = true;
    try {
      await api(`/league/participation/${sport}`, { method: joined ? "DELETE" : "POST" });
      state.leagueParticipation = joined
        ? state.leagueParticipation.filter((item) => item !== sport)
        : [...state.leagueParticipation, sport];
      renderLeagueParticipation();
      toast(t(joined ? "toast_league_left" : "toast_league_joined"));
    } catch (err) {
      toast(translateApiError(err.message), "error");
    } finally {
      btn.disabled = false;
    }
  });
}

async function loadLeagueView() {
  state.leagueViewingGroupId = null;
  try {
    const [league, participation] = await Promise.all([
      api(`/league/current?sport=${state.leagueSport}`),
      api("/league/participation/me"),
    ]);
    state.league = league;
    state.leagueParticipation = participation;
  } catch (err) {
    toast(translateApiError(err.message), "error");
    return;
  }
  renderLeagueView();
}

function renderLeagueParticipation() {
  const joined = state.leagueParticipation?.includes(state.leagueSport);
  document.getElementById("league-participation-status").textContent = t(joined ? "league_participation_on" : "league_participation_off");
  const btn = document.getElementById("btn-league-participation");
  btn.textContent = t(joined ? "btn_league_leave" : "btn_league_join");
  btn.disabled = state.leagueParticipation === null;
}

function renderLeagueView() {
  renderLeagueParticipation();
  const league = state.league;
  const noSeasonEl = document.getElementById("league-no-season");
  const contentEl = document.getElementById("league-content");
  if (!league || !league.season) {
    noSeasonEl.hidden = false;
    contentEl.hidden = true;
    observeReveals();
    return;
  }
  noSeasonEl.hidden = true;
  contentEl.hidden = false;

  const formatSets = league.season.format_sets;
  document.getElementById("league-fixtures-format").textContent = t("league_format_note", {
    n: formatSets, needed: Math.floor((formatSets + 1) / 2),
  });
  renderCurrentLeagueGroupPanel();
  const fixturesEl = document.getElementById("league-fixtures-list");
  if (league.group) {
    renderLeagueFixtures(league.my_fixtures);
  } else {
    fixturesEl.innerHTML = `<p class="empty">${t("league_not_in_group")}</p>`;
  }
  renderLeagueOtherGroups(league.other_groups);
  observeReveals();
}

function renderGroupPanel(name, standings, showBackLink) {
  const nameEl = document.getElementById("league-group-name");
  nameEl.innerHTML = showBackLink
    ? `${escapeHtml(name)} <button type="button" class="btn btn-ghost btn-small" id="btn-back-to-my-group">${t("btn_back_to_my_group")}</button>`
    : escapeHtml(name);
  if (showBackLink) {
    document.getElementById("btn-back-to-my-group").addEventListener("click", () => {
      state.leagueViewingGroupId = null;
      renderCurrentLeagueGroupPanel();
    });
  }
  renderLeagueStandings(standings);
}

function renderCurrentLeagueGroupPanel() {
  const league = state.league;
  if (league.group) {
    renderGroupPanel(t("league_group_label", { name: league.group.name }), league.group.standings, false);
  } else {
    document.getElementById("league-group-name").textContent = t("league_not_in_group");
    document.getElementById("league-standings-list").innerHTML = "";
  }
}

async function viewLeagueGroup(groupId) {
  const league = state.league;
  if (!league) return;
  if (league.group && groupId === league.group.id) {
    state.leagueViewingGroupId = null;
    renderCurrentLeagueGroupPanel();
    return;
  }
  try {
    const group = await api(`/league/groups/${groupId}`);
    state.leagueViewingGroupId = groupId;
    renderGroupPanel(t("league_group_label", { name: group.name }), group.standings, true);
  } catch (err) {
    toast(translateApiError(err.message), "error");
  }
}

function renderLeagueStandings(standings) {
  const el = document.getElementById("league-standings-list");
  if (!standings.length) {
    el.innerHTML = `<p class="empty">${t("empty_ladder")}</p>`;
    return;
  }
  el.innerHTML = standings
    .map(
      (r, i) => `
      <div class="ladder-row league-standings-row reveal reveal-stagger" style="--stagger-index:${i}">
        <div class="ladder-rank">${r.rank}</div>
        <div class="ladder-name">${escapeHtml(r.name)}${r.user_id === state.me?.id ? t("you_suffix") : ""}</div>
        <div class="ladder-rating">${Math.round(r.rating)}</div>
        <div class="league-standing-record">${t("league_record", { won: r.won, lost: r.lost, played: r.played })}</div>
      </div>
    `
    )
    .join("");
  observeReveals();
}

function fixtureOpponent(fixture) {
  const isA = fixture.player_a_id === state.me.id;
  return {
    id: isA ? fixture.player_b_id : fixture.player_a_id,
    name: isA ? fixture.player_b_name : fixture.player_a_name,
  };
}

function renderLeagueFixtures(fixtures) {
  const el = document.getElementById("league-fixtures-list");
  if (!fixtures.length) {
    el.innerHTML = `<p class="empty">${t("league_no_fixtures")}</p>`;
    return;
  }
  el.innerHTML = fixtures
    .map((f, i) => {
      const opp = fixtureOpponent(f);
      let extra = "";
      let actions = "";
      if (f.status === "scheduled") {
        const incoming = f.pending_reschedule && f.pending_reschedule.requester_id !== state.me.id;
        const mine = f.pending_reschedule && f.pending_reschedule.requester_id === state.me.id;
        if (incoming) {
          extra = `
            <div class="reschedule-proposal">
              <p class="form-hint">${t("reschedule_incoming", { name: escapeHtml(opp.name) })}</p>
              ${f.pending_reschedule.proposed_slots
                .map(
                  (s) =>
                    `<button type="button" class="btn btn-ghost btn-small" data-action="accept-reschedule" data-reschedule-id="${f.pending_reschedule.id}" data-slot="${encodeURIComponent(JSON.stringify(s))}">${formatDateTime(s.starts_at)} · ${t("label_court_n", { n: s.court })}</button>`
                )
                .join("")}
              <button type="button" class="btn btn-ghost btn-small" data-action="decline-reschedule" data-reschedule-id="${f.pending_reschedule.id}">${t("btn_decline")}</button>
            </div>`;
        } else if (mine) {
          extra = `<p class="form-hint">${t("reschedule_pending_sent")}</p>`;
        }
        actions = `
          <button type="button" class="btn btn-primary btn-small" data-action="log-fixture" data-opponent-id="${opp.id}">${t("btn_log_match")}</button>
          ${mine ? "" : `<button type="button" class="btn btn-ghost btn-small" data-action="request-reschedule" data-fixture-id="${f.id}">${t("btn_request_new_time")}</button>`}
        `;
      }
      return `
        <div class="match-card fixture-row reveal reveal-stagger" style="--stagger-index:${i % 12}">
          <div class="match-card-top">
            <span class="match-title">${escapeHtml(opp.name)}</span>
            <span class="badge badge-fixture-${f.status}">${t("fixture_status_" + f.status)}</span>
          </div>
          <p class="match-meta">${formatDateTime(f.scheduled_at)} · ${t("label_court_n", { n: f.court })}</p>
          ${extra}
          <div class="match-actions">${actions}</div>
        </div>
      `;
    })
    .join("");
  observeReveals();
}

function wireLeagueFixtureActions() {
  document.getElementById("league-fixtures-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    if (action === "log-fixture") {
      openMatchModal({ opponentId: Number(btn.dataset.opponentId), sport: state.leagueSport });
    } else if (action === "request-reschedule") {
      openRescheduleModal(Number(btn.dataset.fixtureId));
    } else if (action === "accept-reschedule") {
      const slot = JSON.parse(decodeURIComponent(btn.dataset.slot));
      respondReschedule(Number(btn.dataset.rescheduleId), true, slot, btn);
    } else if (action === "decline-reschedule") {
      respondReschedule(Number(btn.dataset.rescheduleId), false, null, btn);
    }
  });
}

async function respondReschedule(rescheduleId, accept, slot, btn) {
  btn.disabled = true;
  try {
    await api(`/league/reschedules/${rescheduleId}/respond`, {
      method: "POST",
      body: accept ? { accept: true, accepted_slot: slot } : { accept: false },
    });
    toast(accept ? t("toast_reschedule_accepted") : t("toast_reschedule_declined"));
    loadLeagueView();
  } catch (err) {
    toast(translateApiError(err.message), "error");
    btn.disabled = false;
  }
}

function renderLeagueOtherGroups(groups) {
  const el = document.getElementById("league-other-groups-list");
  if (!groups.length) {
    el.innerHTML = `<p class="empty">${t("league_no_other_groups")}</p>`;
    return;
  }
  el.innerHTML = groups
    .map((g) => `<button type="button" class="btn btn-ghost btn-small" data-group-id="${g.id}">${t("league_group_label", { name: g.name })}</button>`)
    .join("");
}

function wireLeagueOtherGroups() {
  document.getElementById("league-other-groups-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-group-id]");
    if (!btn) return;
    viewLeagueGroup(Number(btn.dataset.groupId));
  });
}

let rescheduleSelectedSlots = [];

function openRescheduleModal(fixtureId) {
  state.leagueRescheduleFixtureId = fixtureId;
  rescheduleSelectedSlots = [];
  document.getElementById("reschedule-error").textContent = "";
  const listEl = document.getElementById("reschedule-slot-list");
  listEl.innerHTML = "";
  const backdrop = document.getElementById("reschedule-modal-backdrop");
  backdrop.hidden = false;
  requestAnimationFrame(() => backdrop.classList.add("open"));
  api(`/league/slots?season_id=${state.league.season.id}`)
    .then((slots) => renderRescheduleSlots(slots.slice(0, 60)))
    .catch((err) => {
      listEl.innerHTML = `<p class="empty">${translateApiError(err.message)}</p>`;
    });
}

function closeRescheduleModal() {
  const backdrop = document.getElementById("reschedule-modal-backdrop");
  backdrop.classList.remove("open");
  setTimeout(() => (backdrop.hidden = true), 250);
}

function renderRescheduleSlots(slots) {
  rescheduleSelectedSlots = [];
  const listEl = document.getElementById("reschedule-slot-list");
  if (!slots.length) {
    listEl.innerHTML = `<p class="empty">${t("reschedule_no_slots")}</p>`;
    return;
  }
  listEl.dataset.slots = JSON.stringify(slots);
  listEl.innerHTML = slots
    .map(
      (s, i) =>
        `<button type="button" class="btn btn-ghost btn-small reschedule-slot-btn" data-index="${i}">${formatDateTime(s.starts_at)} · ${t("label_court_n", { n: s.court })}</button>`
    )
    .join("");
  listEl.querySelectorAll(".reschedule-slot-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.index);
      const pos = rescheduleSelectedSlots.indexOf(idx);
      if (pos >= 0) {
        rescheduleSelectedSlots.splice(pos, 1);
        btn.classList.remove("active");
      } else if (rescheduleSelectedSlots.length < 3) {
        rescheduleSelectedSlots.push(idx);
        btn.classList.add("active");
      }
    });
  });
}

async function submitReschedule() {
  const errEl = document.getElementById("reschedule-error");
  errEl.textContent = "";
  if (!rescheduleSelectedSlots.length) {
    errEl.textContent = t("error_select_slot");
    return;
  }
  const allSlots = JSON.parse(document.getElementById("reschedule-slot-list").dataset.slots || "[]");
  const proposed = rescheduleSelectedSlots.map((i) => allSlots[i]);
  const btn = document.getElementById("btn-submit-reschedule");
  btn.disabled = true;
  try {
    await api(`/league/fixtures/${state.leagueRescheduleFixtureId}/reschedule`, {
      method: "POST",
      body: { proposed_slots: proposed },
    });
    toast(t("toast_reschedule_proposed"));
    closeRescheduleModal();
    loadLeagueView();
  } catch (err) {
    errEl.textContent = translateApiError(err.message);
  } finally {
    btn.disabled = false;
  }
}

function wireRescheduleModal() {
  document.getElementById("reschedule-modal-close").addEventListener("click", closeRescheduleModal);
  document.getElementById("reschedule-modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "reschedule-modal-backdrop") closeRescheduleModal();
  });
  document.getElementById("btn-submit-reschedule").addEventListener("click", submitReschedule);
}

function formatDateTime(iso) {
  const d = new Date(iso);
  return d.toLocaleString(state.lang === "cs" ? "cs-CZ" : "en-US", {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

// ------------------------------------------------------------- history --

function wireHistoryFilters() {
  document.getElementById("history-filters").addEventListener("click", (e) => {
    const btn = e.target.closest(".sport-tab");
    if (!btn) return;
    document.querySelectorAll("#history-filters .sport-tab").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    state.historySport = btn.dataset.sport;
    loadHistory(state.historySport);
  });
}

async function loadHistory(sport) {
  const query = sport ? `?sport=${sport}` : "";
  const matches = await api(`/matches${query}`);
  const el = document.getElementById("history-list");
  if (!matches.length) {
    el.innerHTML = `<p class="empty">${t("empty_history")}</p>`;
    return;
  }
  el.innerHTML = matches
    .map((m, i) => {
      const winner = state.usersById.get(m.winner_id);
      const loserId = m.winner_id === m.reporter_id ? m.opponent_id : m.reporter_id;
      const loser = state.usersById.get(loserId);
      const winnerName = winner ? winner.name : `Player #${m.winner_id}`;
      const loserName = loser ? loser.name : `Player #${loserId}`;

      let deltaHtml = "";
      if (m.rating_winner_after != null) {
        const wDelta = Math.round(m.rating_winner_after - m.rating_winner_before);
        const lDelta = Math.round(m.rating_loser_after - m.rating_loser_before);
        deltaHtml = `${escapeHtml(winnerName)} <span class="delta up">+${wDelta}</span>, ${escapeHtml(loserName)} <span class="delta down">${lDelta}</span>`;
      } else if (m.status === "voided") {
        deltaHtml = t("delta_no_change");
      } else {
        deltaHtml = t("delta_awaiting");
      }

      return `
        <div class="match-card reveal reveal-stagger" style="--stagger-index:${i % 12}">
          <div class="match-card-top">
            <span class="match-title">${t("match_beat", { winner: `<strong>${escapeHtml(winnerName)}</strong>`, loser: escapeHtml(loserName) })}</span>
            <span class="badge badge-sport-${m.sport}">${SPORT_ICONS[m.sport]}${t("sport_" + m.sport)}</span>
          </div>
          <p class="scoreline">${formatScoreline(m.sets, m.winner_id === m.reporter_id)}</p>
          <p class="match-meta">${formatWhen(m.created_at)}, <span class="badge badge-${m.status}">${t("status_" + m.status)}</span></p>
          <p class="match-meta">${deltaHtml}</p>
        </div>
      `;
    })
    .join("");
  observeReveals();
}

// ---------------------------------------------------------------- play --

function formatExpiresIn(deadlineIso) {
  const diffMs = new Date(deadlineIso).getTime() - Date.now();
  if (diffMs <= 0) return "0m";
  const hours = Math.floor(diffMs / 3600000);
  const mins = Math.floor((diffMs % 3600000) / 60000);
  return hours >= 1 ? `${hours}h ${mins}m` : `${mins}m`;
}

async function loadPlayView() {
  await loadAvailability();
  renderAvailabilityCards();
  if (state.swipeSport && state.availability.has(state.swipeSport)) {
    await loadCandidates(state.swipeSport);
  } else {
    state.swipeSport = null;
    state.swipeCandidates = [];
    document.getElementById("swipe-area").hidden = true;
  }
  await loadConnections();
  observeReveals();
}

async function loadAvailability() {
  const rows = await api("/availability/me");
  state.availability = new Map(rows.map((r) => [r.sport, r.expires_at]));
}

function renderAvailabilityCards() {
  const container = document.getElementById("availability-cards");
  container.innerHTML = state.venue.enabled_sports.map((sport, i) => {
    const expiresAt = state.availability.get(sport);
    const active = !!expiresAt;
    const actions = active
      ? `<button class="btn btn-primary btn-small" data-action="browse" data-sport="${sport}">${t("btn_browse")}</button>
         <button class="btn btn-ghost btn-small" data-action="off" data-sport="${sport}">${t("btn_availability_off")}</button>`
      : `<button class="btn btn-primary btn-small" data-action="on" data-sport="${sport}">${t("btn_availability_on")}</button>`;
    return `
      <div class="availability-card reveal reveal-stagger" style="--stagger-index:${i};--sport-color:var(--sport-${sport})">
        <p class="sport-name">${SPORT_ICONS[sport]}${t("sport_" + sport)}</p>
        <p class="availability-status${active ? " is-active" : ""}">${active ? t("availability_on", { time: formatExpiresIn(expiresAt) }) : t("availability_off")}</p>
        <div class="availability-card-actions">${actions}</div>
      </div>
    `;
  }).join("");
  container.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => handleAvailabilityAction(btn.dataset.action, btn.dataset.sport, btn));
  });
  observeReveals();
}

async function handleAvailabilityAction(action, sport, btn) {
  btn.disabled = true;
  try {
    if (action === "on") {
      await api("/availability", { method: "POST", body: { sport } });
      toast(t("toast_availability_on", { sport: t("sport_" + sport) }));
      await loadAvailability();
      renderAvailabilityCards();
      state.swipeSport = sport;
      await loadCandidates(sport);
    } else if (action === "off") {
      await api(`/availability/${sport}`, { method: "DELETE" });
      toast(t("toast_availability_off", { sport: t("sport_" + sport) }));
      await loadAvailability();
      renderAvailabilityCards();
      if (state.swipeSport === sport) {
        state.swipeSport = null;
        document.getElementById("swipe-area").hidden = true;
      }
    } else if (action === "browse") {
      state.swipeSport = sport;
      await loadCandidates(sport);
    }
  } catch (err) {
    toast(translateApiError(err.message), "error");
    btn.disabled = false;
  }
}

async function loadCandidates(sport) {
  state.swipeCandidates = await api(`/matchmaking/${sport}/candidates`);
  document.getElementById("swipe-area").hidden = false;
  renderSwipeStack();
}

function renderSwipeStack() {
  const stack = document.getElementById("swipe-stack");
  const likeBtn = document.getElementById("btn-like");
  const passBtn = document.getElementById("btn-pass");

  if (!state.swipeCandidates.length) {
    stack.innerHTML = `<div class="swipe-card stack-0"><p class="swipe-empty">${t("swipe_empty")}</p></div>`;
    likeBtn.disabled = true;
    passBtn.disabled = true;
    return;
  }
  likeBtn.disabled = false;
  passBtn.disabled = false;

  stack.innerHTML = state.swipeCandidates
    .slice(0, 2)
    .map(
      (c, i) => `
      <div class="swipe-card stack-${i}" data-id="${c.user_id}">
        <p class="swipe-name">${escapeHtml(c.name)}</p>
        <p class="swipe-rating">${Math.round(c.rating)}</p>
        <p class="swipe-meta">${matchesPlayedLabel(c.matches_played)}</p>
        <p class="swipe-meta">${t("swipe_rating_diff", { n: Math.round(c.rating_diff) })}</p>
      </div>
    `
    )
    .join("");
}

function wireSwipeButtons() {
  document.getElementById("btn-like").addEventListener("click", () => handleSwipe("like"));
  document.getElementById("btn-pass").addEventListener("click", () => handleSwipe("pass"));
}

async function handleSwipe(direction) {
  if (!state.swipeCandidates.length || !state.swipeSport) return;
  const target = state.swipeCandidates[0];
  const topCard = document.querySelector(`.swipe-card[data-id="${target.user_id}"]`);
  if (topCard) topCard.classList.add(direction === "like" ? "leaving-like" : "leaving-pass");
  document.getElementById("btn-like").disabled = true;
  document.getElementById("btn-pass").disabled = true;

  try {
    const result = await api(`/matchmaking/${state.swipeSport}/swipe`, {
      method: "POST",
      body: { target_user_id: target.user_id, direction },
    });
    state.swipeCandidates = state.swipeCandidates.slice(1);
    setTimeout(renderSwipeStack, 350);

    if (result.matched) {
      toast(t("toast_connected", { name: result.connection.name }));
      showConnectionModal(result.connection);
      const sport = state.swipeSport;
      state.swipeSport = null;
      document.getElementById("swipe-area").hidden = true;
      await loadAvailability();
      renderAvailabilityCards();
      await loadConnections();
    }
  } catch (err) {
    toast(translateApiError(err.message), "error");
    setTimeout(renderSwipeStack, 350);
  }
}

function contactInfo(c) {
  return c.phone && c.phone.trim() ? c.phone : c.email;
}

function showConnectionModal(connection) {
  const body = document.getElementById("connection-modal-body");
  body.innerHTML = `
    <div class="connection-badge">${SPORT_ICONS[connection.sport]}</div>
    <h2>${t("connection_headline", { name: escapeHtml(connection.name) })}</h2>
    <p class="connection-rating">${Math.round(connection.rating)}</p>
    <p>${t("connection_hint", { sport: t("sport_" + connection.sport) })}</p>
    <p class="connection-email">${escapeHtml(contactInfo(connection))}</p>
  `;
  const backdrop = document.getElementById("connection-modal-backdrop");
  backdrop.hidden = false;
  requestAnimationFrame(() => backdrop.classList.add("open"));
}

function closeConnectionModal() {
  const backdrop = document.getElementById("connection-modal-backdrop");
  backdrop.classList.remove("open");
  setTimeout(() => (backdrop.hidden = true), 250);
}

function wireConnectionModal() {
  document.getElementById("connection-modal-close").addEventListener("click", closeConnectionModal);
  document.getElementById("connection-modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "connection-modal-backdrop") closeConnectionModal();
  });
}

async function loadConnections() {
  const connections = await api("/matchmaking/connections");
  const el = document.getElementById("connections-list");
  if (!connections.length) {
    el.innerHTML = `<p class="empty">${t("empty_connections")}</p>`;
    return;
  }
  el.innerHTML = connections
    .map(
      (c, i) => `
      <div class="match-card connection-card reveal reveal-stagger" style="--stagger-index:${i % 12}">
        <div class="connection-card-info">
          <span class="connection-card-name">${escapeHtml(c.name)}</span>
          <span class="connection-card-email">${escapeHtml(contactInfo(c))}</span>
        </div>
        <span class="badge badge-sport-${c.sport}">${SPORT_ICONS[c.sport]}${t("sport_" + c.sport)}</span>
      </div>
    `
    )
    .join("");
  observeReveals();
}

// ----------------------------------------------------------- settings --

async function loadSettingsView() {
  document.getElementById("settings-venue-name").textContent = state.venue.name;
  const parts = [];
  if (state.venue.address) parts.push(state.venue.address);
  if (state.venue.latitude != null && state.venue.longitude != null) {
    parts.push(`${state.venue.latitude.toFixed(4)}, ${state.venue.longitude.toFixed(4)}`);
  }
  document.getElementById("settings-venue-location").textContent = parts.join(" | ");
  renderSettingsSports();
  renderSettingsFeatures();
  document.getElementById("settings-league-panels").hidden = !state.venue.enabled_features.includes("league");
  renderSchedulingForm();
  renderLeagueSeasonSportPicker();
}

function renderSettingsSports() {
  const el = document.getElementById("settings-sports-list");
  el.innerHTML = SPORTS.map((sport) => {
    const on = state.venue.enabled_sports.includes(sport);
    return `
      <div class="match-card sport-toggle-row">
        <span class="sport-toggle-info">${SPORT_ICONS[sport]}${t("sport_" + sport)}</span>
        <button type="button" class="sport-toggle-switch${on ? " on" : ""}" data-sport="${sport}" aria-pressed="${on}"></button>
      </div>
    `;
  }).join("");
  el.querySelectorAll(".sport-toggle-switch").forEach((btn) => {
    btn.addEventListener("click", () => toggleVenueSport(btn.dataset.sport, btn));
  });
}

async function toggleVenueSport(sport, btn) {
  const currentlyOn = state.venue.enabled_sports.includes(sport);
  const next = currentlyOn
    ? state.venue.enabled_sports.filter((s) => s !== sport)
    : [...state.venue.enabled_sports, sport];
  if (!next.length) {
    toast(t("error_need_one_sport"), "error");
    return;
  }
  btn.disabled = true;
  try {
    state.venue = await api("/venue/sports", { method: "PATCH", body: { enabled_sports: next } });
    renderSettingsSports();
    renderVenueSportTabs();
    toast(t("toast_sports_updated"));
  } catch (err) {
    toast(translateApiError(err.message), "error");
  } finally {
    btn.disabled = false;
  }
}

function renderSettingsFeatures() {
  const el = document.getElementById("settings-features-list");
  el.innerHTML = FEATURES.map((feature) => {
    const on = state.venue.enabled_features.includes(feature);
    return `
      <div class="match-card sport-toggle-row">
        <span class="sport-toggle-info">${t("feature_" + feature)}</span>
        <button type="button" class="sport-toggle-switch${on ? " on" : ""}" data-feature="${feature}" aria-pressed="${on}"></button>
      </div>
    `;
  }).join("");
  el.querySelectorAll(".sport-toggle-switch").forEach((btn) => {
    btn.addEventListener("click", () => toggleVenueFeature(btn.dataset.feature, btn));
  });
}

async function toggleVenueFeature(feature, btn) {
  const currentlyOn = state.venue.enabled_features.includes(feature);
  const next = currentlyOn
    ? state.venue.enabled_features.filter((f) => f !== feature)
    : [...state.venue.enabled_features, feature];
  btn.disabled = true;
  try {
    state.venue = await api("/venue/features", { method: "PATCH", body: { enabled_features: next } });
    renderSettingsFeatures();
    document.getElementById("settings-league-panels").hidden = !state.venue.enabled_features.includes("league");
    document.querySelectorAll("#nav-authed a[data-feature]").forEach((a) => {
      a.hidden = !state.venue.enabled_features.includes(a.dataset.feature);
    });
    toast(t("toast_features_updated"));
  } catch (err) {
    toast(translateApiError(err.message), "error");
  } finally {
    btn.disabled = false;
  }
}

function renderSchedulingForm() {
  const form = document.getElementById("form-scheduling");
  const countsEl = document.getElementById("scheduling-court-counts");
  countsEl.innerHTML = SPORTS.map(
    (sport) => `
      <div class="match-card sport-toggle-row">
        <span class="sport-toggle-info">${SPORT_ICONS[sport]}${t("sport_" + sport)}</span>
        <input type="number" min="1" class="court-count-input" data-sport="${sport}" value="${state.venue.court_counts[sport]}" />
      </div>
    `
  ).join("");
  form.open_time.value = state.venue.open_time;
  form.close_time.value = state.venue.close_time;
  form.slot_minutes.value = state.venue.slot_minutes;
}

function wireSchedulingForm() {
  document.getElementById("form-scheduling").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("scheduling-error");
    errEl.textContent = "";
    const fd = new FormData(e.target);
    const courtCounts = {};
    document.querySelectorAll("#scheduling-court-counts .court-count-input").forEach((input) => {
      courtCounts[input.dataset.sport] = Number(input.value);
    });
    const submitBtn = e.target.querySelector("button[type=submit]");
    submitBtn.disabled = true;
    try {
      const scheduling = await api("/venue/scheduling", {
        method: "PATCH",
        body: {
          court_counts: courtCounts,
          open_time: fd.get("open_time"),
          close_time: fd.get("close_time"),
          slot_minutes: Number(fd.get("slot_minutes")),
        },
      });
      state.venue = { ...state.venue, ...scheduling };
      toast(t("toast_scheduling_updated"));
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
    } finally {
      submitBtn.disabled = false;
    }
  });
}

function renderLeagueSeasonSportPicker() {
  const box = document.getElementById("league-season-sport-picker");
  box.innerHTML = state.venue.enabled_sports
    .map((sport, i) => `<button type="button" class="${i === 0 ? "active" : ""}" data-sport="${sport}"><span data-i18n="sport_${sport}">${t("sport_" + sport)}</span></button>`)
    .join("");
  decorateSportButtons();
  hideSeasonPreview();
}

function hideSeasonPreview() {
  document.getElementById("league-season-preview").hidden = true;
  document.getElementById("btn-start-season").disabled = true;
}

function renderSeasonPreview(preview) {
  const el = document.getElementById("league-season-preview");
  el.hidden = false;
  let summary = t("season_preview_summary", {
    eligible: preview.eligible_count, groups: preview.group_sizes.length, fixtures: preview.fixture_count,
  });
  if (!preview.feasible) {
    summary += " " + t("season_preview_infeasible", { slots: preview.slot_count });
  }
  el.textContent = summary;
  document.getElementById("btn-start-season").disabled = !preview.feasible || preview.eligible_count < 2;
}

function wireLeagueSeasonForm() {
  document.getElementById("league-season-sport-picker").addEventListener("click", (e) => {
    const btn = e.target.closest("button");
    if (!btn) return;
    document.querySelectorAll("#league-season-sport-picker button").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    hideSeasonPreview();
  });

  document.getElementById("btn-preview-season").addEventListener("click", async () => {
    const errEl = document.getElementById("league-season-error");
    errEl.textContent = "";
    const sportBtn = document.querySelector("#league-season-sport-picker button.active");
    const endsAtDate = document.querySelector('#form-league-season input[name="ends_at"]').value;
    if (!sportBtn || !endsAtDate) {
      errEl.textContent = t("error_season_missing_fields");
      return;
    }
    const endsAtIso = new Date(`${endsAtDate}T23:59:59`).toISOString();
    try {
      const preview = await api(`/league/seasons/preview?sport=${sportBtn.dataset.sport}&ends_at=${encodeURIComponent(endsAtIso)}`);
      renderSeasonPreview(preview);
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
      hideSeasonPreview();
    }
  });

  document.getElementById("form-league-season").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errEl = document.getElementById("league-season-error");
    errEl.textContent = "";
    const fd = new FormData(e.target);
    const sportBtn = document.querySelector("#league-season-sport-picker button.active");
    const endsAtIso = new Date(`${fd.get("ends_at")}T23:59:59`).toISOString();
    const submitBtn = document.getElementById("btn-start-season");
    submitBtn.disabled = true;
    try {
      const season = await api("/league/seasons", {
        method: "POST",
        body: { sport: sportBtn.dataset.sport, ends_at: endsAtIso, format_sets: Number(fd.get("format_sets")) },
      });
      toast(t("toast_season_started"));
      hideSeasonPreview();
      e.target.reset();
      if (state.leagueSport === season.sport) loadLeagueView();
    } catch (err) {
      errEl.textContent = translateApiError(err.message);
      submitBtn.disabled = false;
    }
  });
}

// --------------------------------------------------------- venue picker --

let venueSearchTimer = null;

function wireVenueCombobox() {
  const search = document.getElementById("venue-search");
  const list = document.getElementById("venue-list");

  search.addEventListener("focus", () => searchVenues(search.value));
  search.addEventListener("input", () => {
    document.getElementById("venue-id").value = "";
    clearTimeout(venueSearchTimer);
    venueSearchTimer = setTimeout(() => searchVenues(search.value), 200);
  });
  search.addEventListener("keydown", (e) => {
    const items = [...list.querySelectorAll(".combobox-item")];
    if (!items.length) return;
    let idx = items.findIndex((el) => el.classList.contains("highlighted"));
    if (e.key === "ArrowDown") {
      e.preventDefault();
      idx = (idx + 1) % items.length;
      highlightComboboxItem(items, idx);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      idx = (idx - 1 + items.length) % items.length;
      highlightComboboxItem(items, idx);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const target = idx >= 0 ? items[idx] : items[0];
      if (target) selectVenue(Number(target.dataset.id), target.textContent);
    } else if (e.key === "Escape") {
      closeVenueList();
    }
  });
  search.addEventListener("blur", () => setTimeout(closeVenueList, 150));
  document.addEventListener("click", (e) => {
    if (!document.getElementById("venue-combobox").contains(e.target)) {
      closeVenueList();
    }
  });
}

async function searchVenues(query) {
  const list = document.getElementById("venue-list");
  try {
    const venues = await api(`/venues?q=${encodeURIComponent(query.trim())}`, { auth: false });
    if (!venues.length) {
      list.innerHTML = `<div class="combobox-empty">${t("venue_no_matches")}</div>`;
    } else {
      list.innerHTML = venues.map((v) => `<div class="combobox-item" data-id="${v.id}">${escapeHtml(v.name)}</div>`).join("");
      list.querySelectorAll(".combobox-item").forEach((el) => {
        el.addEventListener("mousedown", (e) => {
          e.preventDefault();
          selectVenue(Number(el.dataset.id), el.textContent);
        });
      });
    }
    list.hidden = false;
  } catch (err) {
    list.innerHTML = `<div class="combobox-empty">${t("venue_no_matches")}</div>`;
    list.hidden = false;
  }
}

function selectVenue(id, name) {
  document.getElementById("venue-search").value = name;
  document.getElementById("venue-id").value = id;
  closeVenueList();
}

function closeVenueList() {
  const list = document.getElementById("venue-list");
  list.hidden = true;
  list.innerHTML = "";
}

let addressSearchTimer = null;

function wireAddressCombobox() {
  const search = document.getElementById("address-search");

  search.addEventListener("input", () => {
    clearTimeout(addressSearchTimer);
    const query = search.value.trim();
    if (query.length < 3) {
      closeAddressList();
      return;
    }
    addressSearchTimer = setTimeout(() => searchAddresses(query), 350);
  });
  search.addEventListener("blur", () => setTimeout(closeAddressList, 150));
  document.addEventListener("click", (e) => {
    if (!document.getElementById("address-combobox").contains(e.target)) {
      closeAddressList();
    }
  });
}

function formatAddressLabel(p) {
  const parts = [];
  const street = [p.street, p.housenumber].filter(Boolean).join(" ");
  if (street) parts.push(street);
  else if (p.name) parts.push(p.name);
  if (p.city) parts.push(p.city);
  if (p.country) parts.push(p.country);
  return parts.join(", ");
}

async function searchAddresses(query) {
  const list = document.getElementById("address-list");
  try {
    const res = await fetch(`https://photon.komoot.io/api/?q=${encodeURIComponent(query)}&limit=8`);
    const data = await res.json();
    let features = data.features || [];
    if (!features.length) {
      closeAddressList();
      return;
    }
    // Photon's own relevance ranking is good, but it can rank the bare street above a
    // specific numbered building even when you typed the number, so once the query has
    // a digit, stable-sort numbered matches first without touching the query itself.
    if (/\d/.test(query)) {
      features = features
        .map((f, i) => ({ f, i }))
        .sort((a, b) => (b.f.properties.housenumber ? 1 : 0) - (a.f.properties.housenumber ? 1 : 0) || a.i - b.i)
        .map(({ f }) => f);
    }
    const seen = new Set();
    const results = [];
    for (const f of features) {
      const label = formatAddressLabel(f.properties);
      if (seen.has(label)) continue;
      seen.add(label);
      results.push({ label, coords: f.geometry.coordinates });
      if (results.length >= 5) break;
    }
    list.innerHTML = results
      .map(({ label, coords: [lon, lat] }) => `<div class="combobox-item" data-label="${escapeHtml(label)}" data-lat="${lat}" data-lon="${lon}">${escapeHtml(label)}</div>`)
      .join("");
    list.querySelectorAll(".combobox-item").forEach((el) => {
      el.addEventListener("mousedown", (e) => {
        e.preventDefault();
        selectAddress(el.dataset.label, el.dataset.lat, el.dataset.lon);
      });
    });
    list.hidden = false;
  } catch (err) {
    closeAddressList();
  }
}

function selectAddress(label, lat, lon) {
  document.getElementById("address-search").value = label;
  document.getElementById("venue-latitude").value = lat;
  document.getElementById("venue-longitude").value = lon;
  document.getElementById("location-status").textContent = t("location_captured", {
    lat: Number(lat).toFixed(4),
    lng: Number(lon).toFixed(4),
  });
  closeAddressList();
}

function closeAddressList() {
  const list = document.getElementById("address-list");
  list.hidden = true;
  list.innerHTML = "";
}

function wireLocationButton() {
  document.getElementById("btn-use-location").addEventListener("click", () => {
    const status = document.getElementById("location-status");
    if (!navigator.geolocation) {
      status.textContent = t("location_unsupported");
      return;
    }
    status.textContent = t("location_locating");
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        document.getElementById("venue-latitude").value = pos.coords.latitude;
        document.getElementById("venue-longitude").value = pos.coords.longitude;
        status.textContent = t("location_captured", {
          lat: pos.coords.latitude.toFixed(4),
          lng: pos.coords.longitude.toFixed(4),
        });
      },
      () => {
        status.textContent = t("location_denied");
      }
    );
  });
}

// -------------------------------------------------------------- modal ---

let opponentCandidates = [];

function wireModal() {
  document.getElementById("modal-close").addEventListener("click", closeMatchModal);
  document.getElementById("modal-backdrop").addEventListener("click", (e) => {
    if (e.target.id === "modal-backdrop") closeMatchModal();
  });
  document.getElementById("form-match").addEventListener("submit", submitMatch);
  wireOpponentCombobox();
  wireSetsFieldset();
}

function wireOpponentCombobox() {
  const search = document.getElementById("opponent-search");
  const list = document.getElementById("opponent-list");

  search.addEventListener("focus", () => renderOpponentList(search.value));
  search.addEventListener("input", () => {
    document.getElementById("opponent-id").value = "";
    updateSetsOpponentLabels();
    renderOpponentList(search.value);
  });
  search.addEventListener("keydown", (e) => {
    const items = [...list.querySelectorAll(".combobox-item")];
    if (!items.length) return;
    let idx = items.findIndex((el) => el.classList.contains("highlighted"));
    if (e.key === "ArrowDown") {
      e.preventDefault();
      idx = (idx + 1) % items.length;
      highlightComboboxItem(items, idx);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      idx = (idx - 1 + items.length) % items.length;
      highlightComboboxItem(items, idx);
    } else if (e.key === "Enter") {
      e.preventDefault();
      selectOpponent(Number((idx >= 0 ? items[idx] : items[0]).dataset.id));
    } else if (e.key === "Escape") {
      closeOpponentList();
    }
  });

  // Blur is the final safety net for closing the list (e.g. tabbing away, or
  // tapping something that isn't caught by the mousedown handling below).
  search.addEventListener("blur", () => setTimeout(closeOpponentList, 150));

  document.addEventListener("click", (e) => {
    if (!document.getElementById("opponent-combobox").contains(e.target)) {
      closeOpponentList();
    }
  });
}

function highlightComboboxItem(items, idx) {
  items.forEach((el, i) => el.classList.toggle("highlighted", i === idx));
  items[idx].scrollIntoView({ block: "nearest" });
}

function renderOpponentList(query) {
  const list = document.getElementById("opponent-list");
  const q = query.trim().toLowerCase();
  const matches = opponentCandidates.filter((u) => u.name.toLowerCase().includes(q));
  if (!matches.length) {
    list.innerHTML = `<div class="combobox-empty">${t("opponent_no_matches")}</div>`;
  } else {
    list.innerHTML = matches.map((u) => `<div class="combobox-item" data-id="${u.id}">${escapeHtml(u.name)}</div>`).join("");
    list.querySelectorAll(".combobox-item").forEach((el) => {
      // mousedown (not click) + preventDefault stops the input from ever blurring
      // mid-selection, so there's no focus/blur race with the handlers above.
      el.addEventListener("mousedown", (e) => {
        e.preventDefault();
        selectOpponent(Number(el.dataset.id));
      });
    });
  }
  list.hidden = false;
}

function selectOpponent(id) {
  const user = state.usersById.get(id);
  if (!user) return;
  document.getElementById("opponent-search").value = user.name;
  document.getElementById("opponent-id").value = id;
  closeOpponentList();
  updateSetsOpponentLabels();
}

function closeOpponentList() {
  const list = document.getElementById("opponent-list");
  list.hidden = true;
  list.innerHTML = "";
}

const MAX_SETS = 5;
const DEFAULT_SET_WINNER_POINTS = 11;
const DEFAULT_SET_LOSER_POINTS = 7;
const REMOVE_SET_ICON = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18" /></svg>`;

function getSelectedOpponent() {
  const id = document.getElementById("opponent-id").value;
  return id ? state.usersById.get(Number(id)) : null;
}

function wireSetsFieldset() {
  document.getElementById("btn-add-set").addEventListener("click", addSetRow);
}

function resetSetsRows() {
  document.getElementById("sets-rows").innerHTML = "";
  addSetRow();
}

function renumberSetBlocks() {
  document.querySelectorAll("#sets-rows .set-block").forEach((block, i) => {
    block.querySelector(".set-row-label").textContent = t("set_number_label", { n: i + 1 });
  });
}

function updateSetsOpponentLabels() {
  const opponent = getSelectedOpponent();
  const label = opponent ? opponent.name : t("label_opponent");
  document.querySelectorAll('#sets-rows .set-quick-btn[data-quick-side="opponent"]').forEach((btn) => {
    btn.textContent = label;
  });
}

function addSetRow() {
  const rows = document.getElementById("sets-rows");
  if (rows.children.length >= MAX_SETS) return;
  const opponent = getSelectedOpponent();
  const opponentLabel = opponent ? opponent.name : t("label_opponent");
  const block = document.createElement("div");
  block.className = "set-block";
  block.innerHTML = `
    <div class="set-block-head">
      <span class="set-row-label"></span>
      <button type="button" class="set-remove" aria-label="${t("btn_remove_set")}">${REMOVE_SET_ICON}</button>
    </div>
    <div class="set-quick">
      <button type="button" class="set-quick-btn" data-quick-side="reporter">${escapeHtml(state.me.name)}</button>
      <button type="button" class="set-quick-btn" data-quick-side="opponent">${escapeHtml(opponentLabel)}</button>
    </div>
    <button type="button" class="set-exact-toggle">${t("btn_enter_exact_score")}</button>
    <div class="set-exact" hidden>
      <input type="number" min="0" step="1" data-side="reporter" />
      <span class="set-exact-dash">-</span>
      <input type="number" min="0" step="1" data-side="opponent" />
    </div>
  `;
  block.querySelector(".set-remove").addEventListener("click", () => removeSetRow(block));
  block.querySelectorAll(".set-quick-btn").forEach((btn) => {
    btn.addEventListener("click", () => pickQuickWinner(block, btn.dataset.quickSide));
  });
  block.querySelector(".set-exact-toggle").addEventListener("click", () => toggleExactMode(block));
  rows.appendChild(block);
  renumberSetBlocks();
  updateSetsButtons();
}

function pickQuickWinner(block, side) {
  block.querySelectorAll(".set-quick-btn").forEach((b) => b.classList.toggle("active", b.dataset.quickSide === side));
  block.querySelector('.set-exact input[data-side="reporter"]').value =
    side === "reporter" ? DEFAULT_SET_WINNER_POINTS : DEFAULT_SET_LOSER_POINTS;
  block.querySelector('.set-exact input[data-side="opponent"]').value =
    side === "opponent" ? DEFAULT_SET_WINNER_POINTS : DEFAULT_SET_LOSER_POINTS;
}

function toggleExactMode(block) {
  const quick = block.querySelector(".set-quick");
  const exact = block.querySelector(".set-exact");
  const toggleBtn = block.querySelector(".set-exact-toggle");
  const goingToExact = exact.hidden;
  exact.hidden = !goingToExact;
  quick.hidden = goingToExact;
  toggleBtn.textContent = goingToExact ? t("btn_use_quick_pick") : t("btn_enter_exact_score");
}

function removeSetRow(block) {
  const rows = document.getElementById("sets-rows");
  if (rows.children.length <= 1) return;
  block.remove();
  renumberSetBlocks();
  updateSetsButtons();
}

function updateSetsButtons() {
  const rows = document.getElementById("sets-rows");
  document.getElementById("btn-add-set").disabled = rows.children.length >= MAX_SETS;
  rows.querySelectorAll(".set-remove").forEach((btn) => (btn.disabled = rows.children.length <= 1));
}

function openMatchModal(opts) {
  opponentCandidates = [...state.usersById.values()].filter((u) => u.id !== state.me.id).sort((a, b) => a.name.localeCompare(b.name));
  document.getElementById("match-error").textContent = "";
  document.getElementById("form-match").reset();
  document.getElementById("opponent-list").hidden = true;
  renderSportPicker(opts && opts.sport);
  resetSetsRows();
  if (opts && opts.opponentId) selectOpponent(opts.opponentId);
  const backdrop = document.getElementById("modal-backdrop");
  backdrop.hidden = false;
  requestAnimationFrame(() => backdrop.classList.add("open"));
}

function closeMatchModal() {
  const backdrop = document.getElementById("modal-backdrop");
  backdrop.classList.remove("open");
  setTimeout(() => (backdrop.hidden = true), 250);
}

async function submitMatch(e) {
  e.preventDefault();
  const errEl = document.getElementById("match-error");
  errEl.textContent = "";
  const opponentId = document.getElementById("opponent-id").value;
  if (!opponentId) {
    errEl.textContent = t("error_select_opponent");
    return;
  }
  const sets = [];
  for (const block of document.querySelectorAll("#sets-rows .set-block")) {
    const reporterVal = block.querySelector('.set-exact input[data-side="reporter"]').value;
    const opponentVal = block.querySelector('.set-exact input[data-side="opponent"]').value;
    if (reporterVal === "" || opponentVal === "") {
      errEl.textContent = t("error_incomplete_sets");
      return;
    }
    sets.push({ reporter_points: Number(reporterVal), opponent_points: Number(opponentVal) });
  }
  const sportBtn = document.querySelector("#sport-picker button.active");
  const submitBtn = e.target.querySelector("button[type=submit]");
  submitBtn.disabled = true;
  try {
    await api("/matches", {
      method: "POST",
      body: {
        sport: sportBtn.dataset.sport,
        opponent_id: Number(opponentId),
        sets,
      },
    });
    toast(t("toast_logged"));
    closeMatchModal();
    if (state.view === "dashboard") loadDashboard();
    if (state.view === "league") loadLeagueView();
  } catch (err) {
    errEl.textContent = translateApiError(err.message);
  } finally {
    submitBtn.disabled = false;
  }
}

bootstrap();
