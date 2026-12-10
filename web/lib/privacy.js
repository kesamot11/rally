// The text of the privacy page (/privacy): what GDPR art. 13 asks a service to tell people
// when it collects their data. Kept apart from i18n.js because it is a document, not labels.
// `meta` is GET /meta: who runs this deployment (controller, privacy_contact, processors) and
// whether it sends e-mail. Change the text here whenever the app starts keeping something new.
//
// Each language returns a list of [heading, paragraphs].

const TEXT = {
  cs: ({ controller, privacy_contact: contact, processors, mail }) => [
    ['Kdo za údaje odpovídá', [
      controller
        ? `Správcem tvých osobních údajů je ${controller}.`
        : 'Správcem tvých osobních údajů je klub, do jehož ligy ses přihlásil(a).',
      contact
        ? `S čímkoli ohledně svých údajů napiš na ${contact}.`
        : 'S čímkoli ohledně svých údajů se obrať na správce svého klubu.',
    ]],
    ['Co ukládáme a proč', [
      'Jméno, e-mail a heslo, abys měl(a) účet a mohl(a) se přihlásit. Heslo ukládáme jen jako otisk, ze kterého se nedá přečíst. Bez těchto údajů se ligy zúčastnit nejde.',
      'Telefon, pokud ho vyplníš, aby se s tebou soupeř mohl domluvit na zápase. Je nepovinný.',
      'Přihlášky do kol, výsledky zápasů a rating, který se z nich počítá. To je liga sama.',
      'Jazyk, ve kterém aplikaci používáš, a jestli chceš dostávat oznámení e-mailem.',
      'Právním důvodem je plnění služby, o kterou jsi registrací požádal(a) (čl. 6 odst. 1 písm. b GDPR), a oprávněný zájem klubu vést výsledky své ligy a dát ti vědět, když se v ní něco děje (čl. 6 odst. 1 písm. f GDPR). O souhlas nežádáme, protože se o něj žádné zpracování neopírá.',
      'Los a rating počítá aplikace sama. Týkají se jen ligy a nemají pro tebe žádné právní ani podobně závažné účinky.',
    ]],
    ['Kdo co vidí', [
      'Ostatní členové tvého klubu vidí tvoje jméno, rating a výsledky zápasů.',
      'Tvůj e-mail a telefon vidí jen soupeř, kterého ti aplikace nalosuje, a správce klubu.',
      'Mimo klub se z aplikace nic nezveřejňuje. Údaje nikomu neprodáváme a nepoužíváme je k reklamě.',
    ]],
    ['Kdo údaje zpracovává pro nás', [
      `Aplikace běží na serverech poskytovatele hostingu${mail ? ' a e-maily rozesílá poskytovatel e-mailové služby' : ''}. Údaje zpracovávají jen podle našich pokynů, na základě smlouvy o zpracování osobních údajů.`,
      ...(processors ? [`Jsou to: ${processors}.`] : []),
      'Pokud některý z nich sídlí mimo Evropský hospodářský prostor, předávají se mu údaje na základě rozhodnutí Evropské komise o odpovídající ochraně (EU–US Data Privacy Framework) nebo standardních smluvních doložek.',
      'Poskytovatel hostingu si po omezenou dobu vede technické záznamy o provozu, ve kterých je IP adresa a čas požadavku.',
      'Kdo zakládá nový klub a píše jeho adresu, tomu ji napovídá služba Photon (komoot GmbH, Německo). Dostane psaný text adresy a IP adresu.',
    ]],
    ['Jak dlouho údaje držíme', [
      'Dokud máš účet. Když ho smažeš ty nebo správce klubu, hned se smaže jméno, e-mail, telefon i heslo. Výsledky tvých zápasů zůstanou soupeřům v historii, ale bez tvého jména (jako „Bývalý hráč“).',
      ...(mail ? ['Účet, u kterého nikdo do 7 dnů nepotvrdí e-mail, se smaže sám.'] : []),
      'Přihlášení vyprší po 30 dnech, odkazy z e-mailů nejpozději po 48 hodinách.',
    ]],
    ['Co se ukládá v prohlížeči', [
      'Aplikace nepoužívá cookies ani měření návštěvnosti a kromě napovídání adres zmíněného výše nenačítá nic z cizích serverů. V úložišti prohlížeče si drží jen to, bez čeho by nefungovala: přihlášení, zvolený jazyk a světlý nebo tmavý vzhled. Proto se neptá na souhlas s cookies.',
    ]],
    ['Tvoje práva', [
      'V menu pod „Můj účet“ si opravíš jméno a telefon, stáhneš všechno, co o tobě máme, vypneš oznámení e-mailem a smažeš účet.',
      'Máš právo na přístup ke svým údajům, na jejich opravu, výmaz, omezení zpracování a přenositelnost. Proti zpracování, které se opírá o oprávněný zájem, můžeš vznést námitku. Stačí napsat na adresu uvedenou nahoře; odpověď dostaneš do měsíce. Stejně si řekni o změnu e-mailové adresy.',
      'Pokud si myslíš, že s tvými údaji zacházíme špatně, můžeš podat stížnost u Úřadu pro ochranu osobních údajů (uoou.gov.cz).',
    ]],
  ],
  en: ({ controller, privacy_contact: contact, processors, mail }) => [
    ['Who is responsible', [
      controller
        ? `The controller of your personal data is ${controller}.`
        : 'The controller of your personal data is the club whose league you joined.',
      contact
        ? `For anything about your data, write to ${contact}.`
        : "For anything about your data, ask your club's admin.",
    ]],
    ['What we keep and why', [
      'Your name, e-mail and password, so that you have an account and can sign in. The password is kept only as a hash it cannot be read from. Without these you cannot take part in the league.',
      'Your phone number, if you give it, so that your opponent can arrange the match with you. It is optional.',
      'Your signups for rounds, your match results and the rating calculated from them. That is the league itself.',
      'The language you use the app in, and whether you want notifications by e-mail.',
      "The legal grounds are providing the service you asked for by registering (GDPR art. 6(1)(b)) and the club's legitimate interest in keeping its league's results and telling you when something happens in it (GDPR art. 6(1)(f)). We do not ask for consent, because no processing relies on it.",
      'The draw and the rating are calculated by the app. They concern the league only and have no legal or similarly significant effect on you.',
    ]],
    ['Who sees what', [
      'The other members of your club see your name, rating and match results.',
      "Your e-mail and phone are seen only by the opponent you are drawn against and by your club's admin.",
      'Nothing is published outside the club. We do not sell your data or use it for advertising.',
    ]],
    ['Who processes the data for us', [
      `The app runs on the servers of a hosting provider${mail ? ', and e-mails are sent by an e-mail delivery provider' : ''}. They process the data only on our instructions, under a data processing agreement.`,
      ...(processors ? [`They are: ${processors}.`] : []),
      "If one of them is based outside the European Economic Area, data is transferred to it under the European Commission's adequacy decision (the EU–US Data Privacy Framework) or standard contractual clauses.",
      'The hosting provider keeps technical logs for a limited time; they contain the IP address and time of a request.',
      "When somebody registers a new club and types its address, the Photon service (komoot GmbH, Germany) suggests addresses. It receives the typed text and the IP address.",
    ]],
    ['How long we keep it', [
      "For as long as you have an account. When you or your club's admin delete it, your name, e-mail, phone and password are deleted at once. Your match results stay in your opponents' history, but without your name (as “Former player”).",
      ...(mail ? ['An account whose e-mail nobody confirms within 7 days deletes itself.'] : []),
      'A sign-in expires after 30 days, links from e-mails after 48 hours at the latest.',
    ]],
    ['What is stored in your browser', [
      'The app uses no cookies and no analytics and, apart from the address suggestions mentioned above, loads nothing from other servers. Your browser stores only what the app cannot work without: your sign-in, the language you chose and the light or dark look. That is why there is no cookie banner.',
    ]],
    ['Your rights', [
      'Under “My account” in the menu you can correct your name and phone, download everything we hold about you, switch off e-mail notifications and delete your account.',
      'You have the right to access your data, to have it corrected or erased, to restrict its processing and to take it elsewhere. You can object to processing that relies on legitimate interest. Write to the address above and you will get an answer within a month. Ask the same way to change your e-mail address.',
      'If you think we handle your data wrongly, you can complain to your data protection authority; in Czechia that is the Office for Personal Data Protection (uoou.gov.cz).',
    ]],
  ],
};

export const privacyText = (lang, meta) => (TEXT[lang] || TEXT.en)(meta);
