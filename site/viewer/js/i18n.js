// Languages of Oko3D Online: English, German and Slovenian.
//
// The page is written in English. The English text is the key: t('Measure')
// gives the text in the current language, or the English text if there is no
// translation. {0}, {1} ... are filled in from the other arguments.
// translatePage() puts the current language into the HTML (text, title,
// placeholder and the data-title / data-text of the desktop-only panels).
//
// The language comes from ?lang=de in the address, else the language the
// visitor last picked on oko3d.com or here (localStorage "oko3d-lang", shared
// with the website), else the browser's language, else English.

export const LANGUAGES = [
  { code: 'en', label: 'EN', name: 'English', locale: 'en-GB' },
  { code: 'de', label: 'DE', name: 'Deutsch', locale: 'de-DE' },
  { code: 'sl', label: 'SLO', name: 'Slovenščina', locale: 'sl-SI' },
];
const STORAGE_KEY = 'oko3d-lang';

// English -> [German, Slovenian]. Terms follow the desktop app's translations.
const TEXT = {
  // Page
  'Oko3D Online: open STEP, IGES and STL files in your browser': [
    'Oko3D Online: STEP-, IGES- und STL-Dateien im Browser öffnen',
    'Oko3D Online: odprite datoteke STEP, IGES in STL v brskalniku'],
  'Open STEP, IGES, STL and other 3D CAD files in your browser. Look at the model tree, measure, cut and explode. Your file stays on your computer.': [
    'Öffnen Sie STEP-, IGES-, STL- und andere 3D-CAD-Dateien im Browser. Modellbaum ansehen, messen, schneiden und auseinanderziehen. Ihre Datei bleibt auf Ihrem Computer.',
    'Odprite datoteke STEP, IGES, STL in druge 3D CAD datoteke v brskalniku. Oglejte si drevo modela, merite, prerežite in razstavite model. Datoteka ostane na vašem računalniku.'],
  'Language': ['Sprache', 'Jezik'],

  // Top bar
  'Close the file': ['Datei schließen', 'Zapri datoteko'],
  'Open a file (Ctrl+O)': ['Datei öffnen  (Strg+O)', 'Odpri datoteko  (Ctrl+O)'],
  'Oko3D for Windows, macOS and Linux has all the tools': [
    'Oko3D für Windows, macOS und Linux hat alle Werkzeuge',
    'Oko3D za Windows, macOS in Linux ima vsa orodja'],
  'Get the desktop app': ['Zur Desktop-App', 'Namizna aplikacija'],

  // Tool rail
  'Model tree': ['Modellbaum', 'Drevo modela'],
  'Measure (M)': ['Messen  (M)', 'Merjenje  (M)'],
  'Section view': ['Schnittansicht', 'Prerez'],
  'Exploded view': ['Explosionsansicht', 'Razstavljeni pogled'],
  'Notes and markups (desktop app)': ['Notizen und Markierungen (Desktop-App)', 'Opombe in oznake (namizna aplikacija)'],
  'Saved views (desktop app)': ['Gespeicherte Ansichten (Desktop-App)', 'Shranjeni pogledi (namizna aplikacija)'],
  'Bill of materials (desktop app)': ['Stückliste (Desktop-App)', 'Kosovnica (namizna aplikacija)'],
  'Interference check (desktop app)': ['Kollisionsprüfung (Desktop-App)', 'Preverjanje prekrivanja (namizna aplikacija)'],
  'Compare two models (desktop app)': ['Zwei Modelle vergleichen (Desktop-App)', 'Primerjava dveh modelov (namizna aplikacija)'],
  'Keyboard and mouse': ['Tastatur und Maus', 'Tipkovnica in miška'],

  // Model panel
  'Model': ['Modell', 'Model'],
  'Show all parts': ['Alle Teile anzeigen', 'Prikaži vse dele'],
  'Close the panel': ['Bereich schließen', 'Zapri ploščo'],
  'Search part name...': ['Teilename suchen…', 'Išči ime dela…'],
  'No model open.': ['Kein Modell geöffnet.', 'Noben model ni odprt.'],
  'Show or hide': ['Ein- oder ausblenden', 'Prikaži ali skrij'],
  'Unnamed': ['Unbenannt', 'Brez imena'],
  'Part': ['Teil', 'Del'],

  // Measure panel
  'Measure': ['Messen', 'Merjenje'],
  'Distance between two points': ['Abstand zwischen zwei Punkten', 'Razdalja med dvema točkama'],
  'Radius and diameter (desktop app)': ['Radius und Durchmesser (Desktop-App)', 'Polmer in premer (namizna aplikacija)'],
  'Angle (desktop app)': ['Winkel (Desktop-App)', 'Kot (namizna aplikacija)'],
  'Minimum distance (desktop app)': ['Mindestabstand (Desktop-App)', 'Najmanjša razdalja (namizna aplikacija)'],
  'Area and volume of a part: see the inspector on the right': [
    'Fläche und Volumen eines Teils: siehe Inspektor rechts',
    'Površina in prostornina dela: glejte inšpektor na desni'],
  'Click two points. Snaps to corners. Radius, angle and minimum distance are in the desktop app.': [
    'Klicken Sie auf zwei Punkte. Rastet an Ecken ein. Radius, Winkel und Mindestabstand gibt es in der Desktop-App.',
    'Kliknite dve točki. Pripne se na oglišča. Polmer, kot in najmanjša razdalja so v namizni aplikaciji.'],
  'Results': ['Ergebnisse', 'Rezultati'],
  'Clear': ['Löschen', 'Počisti'],
  'No measurements yet.': ['Noch keine Messungen.', 'Še ni meritev.'],
  'Remove': ['Entfernen', 'Odstrani'],
  'Distance {0}': ['Abstand {0}', 'Razdalja {0}'],
  'Distance: click the second point (snaps to corners) · Esc: cancel': [
    'Abstand: zweiten Punkt anklicken (rastet an Ecken ein) · Esc: abbrechen',
    'Razdalja: kliknite drugo točko (pripne se na oglišča) · Esc: prekliči'],
  'Distance: click the first point (snaps to corners)': [
    'Abstand: ersten Punkt anklicken (rastet an Ecken ein)',
    'Razdalja: kliknite prvo točko (pripne se na oglišča)'],

  // Section panel
  'Section': ['Schnitt', 'Prerez'],
  'Add a plane': ['Ebene hinzufügen', 'Dodaj ravnino'],
  '{0} plane': ['{0}-Ebene', 'Ravnina {0}'],
  'Z plane': ['Z-Ebene', 'Ravnina Z'],
  'Show the plane outline': ['Umriss der Ebene anzeigen', 'Prikaži obris ravnine'],
  'Flip: keep the other side': ['Umkehren: andere Seite behalten', 'Obrni: ohrani drugo stran'],
  'Remove the plane': ['Ebene entfernen', 'Odstrani ravnino'],
  'One plane in the browser. The desktop app has up to three, and planes on a face.': [
    'Im Browser eine Ebene. Die Desktop-App bietet bis zu drei, auch Ebenen auf einer Fläche.',
    'V brskalniku ena ravnina. Namizna aplikacija jih ima do tri, tudi ravnine na ploskvi.'],
  'Open a model first.': ['Öffnen Sie zuerst ein Modell.', 'Najprej odprite model.'],

  // Exploded view panel
  'Distance': ['Abstand', 'Razdalja'],
  'Reset': ['Zurücksetzen', 'Ponastavi'],
  'Each part moves away from the middle of the assembly. Dragging single parts is in the desktop app.': [
    'Jedes Teil bewegt sich von der Mitte der Baugruppe weg. Einzelne Teile ziehen können Sie in der Desktop-App.',
    'Vsak del se odmakne od središča sklopa. Premikanje posameznih delov je v namizni aplikaciji.'],

  // Keyboard and mouse
  'Left drag': ['Linke Maustaste ziehen', 'Vlečenje z levo tipko'],
  'Rotate': ['Drehen', 'Vrtenje'],
  'Middle or right drag': ['Mittlere oder rechte Maustaste ziehen', 'Vlečenje s srednjo ali desno tipko'],
  'Pan': ['Verschieben', 'Premik'],
  'Wheel': ['Mausrad', 'Kolesce'],
  'Zoom to the cursor': ['Zum Mauszeiger zoomen', 'Povečava proti kazalcu'],
  'Click': ['Klick', 'Klik'],
  'Select a part': ['Teil auswählen', 'Izbira dela'],
  'Ctrl+click': ['Strg+Klick', 'Ctrl+klik'],
  'Add to the selection': ['Zur Auswahl hinzufügen', 'Dodaj k izboru'],
  'Double-click': ['Doppelklick', 'Dvojni klik'],
  'Set the rotation centre': ['Drehpunkt setzen', 'Nastavi središče vrtenja'],
  'Fit all': ['Alles einpassen', 'Prilagodi vse'],
  'Cancel, clear the selection': ['Abbrechen, Auswahl aufheben', 'Prekliči, počisti izbor'],
  'Ctrl+O': ['Strg+O', 'Ctrl+O'],
  'Open a file': ['Datei öffnen', 'Odpri datoteko'],
  'Oko3D Online uses three.js, occt-import-js (Open CASCADE), Inter and Lucide.': [
    'Oko3D Online verwendet three.js, occt-import-js (Open CASCADE), Inter und Lucide.',
    'Oko3D Online uporablja three.js, occt-import-js (Open CASCADE), Inter in Lucide.'],
  'Licences': ['Lizenzen', 'Licence'],

  // Tools that are only in the desktop app
  'Notes and markups': ['Notizen und Markierungen', 'Opombe in oznake'],
  'Put notes, arrows and markups on the model and save them in a small file next to it.': [
    'Notizen, Pfeile und Markierungen am Modell anbringen und in einer kleinen Datei daneben speichern.',
    'Na model dodajte opombe, puščice in oznake ter jih shranite v majhno datoteko poleg njega.'],
  'Saved views': ['Gespeicherte Ansichten', 'Shranjeni pogledi'],
  'Save camera positions, section planes and visibility, and go back to them with one click.': [
    'Kamerapositionen, Schnittebenen und Sichtbarkeit speichern und mit einem Klick wiederherstellen.',
    'Shranite položaje kamere, ravnine prereza in vidnost ter se k njim vrnite z enim klikom.'],
  'Bill of materials': ['Stückliste', 'Kosovnica'],
  'A parts list with quantities, materials and weights, exported to Excel or CSV.': [
    'Eine Teileliste mit Mengen, Werkstoffen und Gewichten, als Excel- oder CSV-Datei.',
    'Seznam delov s količinami, materiali in masami, izvožen v Excel ali CSV.'],
  'Interference check': ['Kollisionsprüfung', 'Preverjanje prekrivanja'],
  'Finds parts that overlap or touch, with the overlapping volume of each pair.': [
    'Findet Teile, die sich überschneiden oder berühren, mit dem Überschneidungsvolumen jedes Paares.',
    'Poišče dele, ki se prekrivajo ali dotikajo, s prostornino prekrivanja za vsak par.'],
  'Compare two models': ['Zwei Modelle vergleichen', 'Primerjava dveh modelov'],
  'Shows what changed between two versions as a colour map, also STEP against STL, with a PDF or HTML report.': [
    'Zeigt als Farbkarte, was sich zwischen zwei Versionen geändert hat, auch STEP gegen STL, mit einem PDF- oder HTML-Bericht.',
    'Z barvno karto pokaže, kaj se je spremenilo med dvema različicama, tudi STEP proti STL, s poročilom v PDF ali HTML.'],
  'This tool needs more computing power than a browser tab has, so it is only in the free desktop app for Windows, macOS and Linux.': [
    'Dieses Werkzeug braucht mehr Rechenleistung, als ein Browser-Tab bietet. Es gibt es daher nur in der kostenlosen Desktop-App für Windows, macOS und Linux.',
    'To orodje potrebuje več računske moči, kot jo ima zavihek brskalnika, zato je na voljo le v brezplačni namizni aplikaciji za Windows, macOS in Linux.'],
  'Download Oko3D': ['Oko3D herunterladen', 'Prenesi Oko3D'],

  // Welcome
  'Open, inspect and measure 3D CAD models in your browser.': [
    '3D-CAD-Modelle im Browser öffnen, prüfen und messen.',
    'Odpirajte, preglejujte in merite 3D CAD modele v brskalniku.'],
  'Drop a CAD file here or click to open': [
    'CAD-Datei hierher ziehen oder zum Öffnen klicken',
    'Spustite datoteko CAD sem ali kliknite za odpiranje'],
  'The file is opened on your computer. It is never uploaded.': [
    'Die Datei wird auf Ihrem Computer geöffnet und nie hochgeladen.',
    'Datoteka se odpre na vašem računalniku in se nikamor ne naloži.'],
  'Try a sample model': ['Beispielmodell ausprobieren', 'Preizkusite vzorčni model'],
  'Drop the file to open it': ['Datei loslassen, um sie zu öffnen', 'Spustite datoteko, da jo odprete'],

  // Opening files
  'Reading the file…': ['Datei wird gelesen…', 'Berem datoteko…'],
  'Reading the file… The first STEP or IGES file takes a little longer, because the reader (about 8 MB) is loaded first.': [
    'Datei wird gelesen… Die erste STEP- oder IGES-Datei dauert etwas länger, weil zuerst das Leseprogramm (etwa 8 MB) geladen wird.',
    'Berem datoteko… Prva datoteka STEP ali IGES traja malo dlje, ker se mora najprej naložiti bralnik (približno 8 MB).'],
  'Oko3D Online cannot open .{0} files. Try STEP, IGES, BREP, STL, OBJ, PLY, 3MF or glTF.': [
    'Oko3D Online kann keine .{0}-Dateien öffnen. Versuchen Sie STEP, IGES, BREP, STL, OBJ, PLY, 3MF oder glTF.',
    'Oko3D Online ne odpre datotek .{0}. Poskusite STEP, IGES, BREP, STL, OBJ, PLY, 3MF ali glTF.'],
  'the file has no surfaces to show.': ['die Datei enthält keine darstellbaren Flächen.', 'datoteka nima površin za prikaz.'],
  'Could not open {0}: {1}': ['{0} konnte nicht geöffnet werden: {1}', 'Datoteke {0} ni bilo mogoče odpreti: {1}'],
  'The file reader stopped.': ['Das Lesen der Datei wurde abgebrochen.', 'Branje datoteke se je ustavilo.'],
  'OpenCascade could not read this file.': ['OpenCascade konnte diese Datei nicht lesen.', 'OpenCascade te datoteke ne zna prebrati.'],
  'This model is large, so edge lines are left out to keep it fast.': [
    'Das Modell ist groß, daher werden die Kantenlinien weggelassen, damit es flüssig bleibt.',
    'Model je velik, zato so robne črte izpuščene, da prikaz ostane hiter.'],
  'Loading the sample…': ['Beispiel wird geladen…', 'Nalagam vzorec…'],
  'the sample is missing': ['das Beispiel fehlt', 'vzorec manjka'],
  'Could not load the sample: {0}': ['Das Beispiel konnte nicht geladen werden: {0}', 'Vzorca ni bilo mogoče naložiti: {0}'],

  // Floating toolbar
  'Select (Esc)': ['Auswählen  (Esc)', 'Izbira  (Esc)'],
  'Fit all (F)': ['Alles einpassen  (F)', 'Prilagodi vse  (F)'],
  'Display: shaded with edges': ['Darstellung: schattiert mit Kanten', 'Prikaz: senčeno z robovi'],
  'Display: shaded': ['Darstellung: schattiert', 'Prikaz: senčeno'],
  'Standard views': ['Standardansichten', 'Standardni pogledi'],
  'Isometric': ['Isometrisch', 'Izometrično'],
  'Front': ['Vorne', 'Spredaj'],
  'Back': ['Hinten', 'Zadaj'],
  'Left': ['Links', 'Levo'],
  'Right': ['Rechts', 'Desno'],
  'Top': ['Oben', 'Zgoraj'],
  'Bottom': ['Unten', 'Spodaj'],
  'Zoom to the selection': ['Auf Auswahl zoomen', 'Povečaj na izbor'],
  'Save a screenshot (PNG). Shift+click: transparent background.': [
    'Bildschirmfoto speichern (PNG). Umschalt+Klick: transparenter Hintergrund.',
    'Shrani posnetek zaslona (PNG). Shift+klik: prozorno ozadje.'],
  'Screenshot saved to your downloads.': ['Bildschirmfoto in Ihren Downloads gespeichert.', 'Posnetek zaslona je shranjen med prenose.'],

  // Inspector
  'Nothing open': ['Nichts geöffnet', 'Nič ni odprto'],
  'Open a file to see its size and properties here.': [
    'Öffnen Sie eine Datei, um hier ihre Größe und Eigenschaften zu sehen.',
    'Odprite datoteko, da tukaj vidite njeno velikost in lastnosti.'],
  'Isolate': ['Isolieren', 'Izoliraj'],
  'Hide': ['Ausblenden', 'Skrij'],
  'Zoom to': ['Heranzoomen', 'Povečaj nanj'],
  'Source file': ['Quelldatei', 'Izvorna datoteka'],
  'Format': ['Format', 'Format'],
  'File units': ['Dateieinheit', 'Enota datoteke'],
  '{0} (assumed)': ['{0} (angenommen)', '{0} (privzeto)'],
  'General': ['Allgemein', 'Splošno'],
  'Parts': ['Teile', 'Deli'],
  'Triangles': ['Dreiecke', 'Trikotniki'],
  'Faces': ['Flächen', 'Ploskve'],
  'Size': ['Größe', 'Velikost'],
  'Mass properties': ['Masseeigenschaften', 'Masne lastnosti'],
  'Volume': ['Volumen', 'Prostornina'],
  'Surface area': ['Oberfläche', 'Površina'],
  'Centre of mass': ['Schwerpunkt', 'Težišče'],
  'Topology': ['Topologie', 'Topologija'],
  'Selection': ['Auswahl', 'Izbor'],
  'Model · {0}': ['Modell · {0}', 'Model · {0}'],
  'Mesh files do not store units, so millimetres are assumed.': [
    'Netzdateien speichern keine Einheiten, daher werden Millimeter angenommen.',
    'Mrežne datoteke ne hranijo enot, zato so privzeti milimetri.'],
  'Worked out from the displayed shape, so close but not exact. Volume is right only for closed parts.': [
    'Aus der angezeigten Form berechnet, daher nah dran, aber nicht exakt. Das Volumen stimmt nur bei geschlossenen Teilen.',
    'Izračunano iz prikazane oblike, zato približno, ne pa natančno. Prostornina je pravilna samo pri zaprtih delih.'],

  // Status bar
  'Left: rotate · Middle: pan · Wheel: zoom · Double-click: set rotation centre': [
    'Links: drehen · Mitte: verschieben · Rad: zoomen · Doppelklick: Drehpunkt setzen',
    'Levi: vrtenje · Srednji: premik · Kolesce: povečava · Dvojni klik: središče vrtenja'],
};

// Counted words, by the plural forms of each language (Intl.PluralRules).
const COUNTED = {
  parts: {
    en: { one: '{n} part', other: '{n} parts' },
    de: { one: '{n} Teil', other: '{n} Teile' },
    sl: { one: '{n} del', two: '{n} dela', few: '{n} deli', other: '{n} delov' },
  },
  hidden: {
    en: { other: '{n} hidden' },
    de: { other: '{n} ausgeblendet' },
    sl: { one: '{n} skrit', two: '{n} skrita', few: '{n} skriti', other: '{n} skritih' },
  },
  selected: {
    en: { other: '{n} selected' },
    de: { other: '{n} ausgewählt' },
    sl: { one: '{n} izbran', two: '{n} izbrana', few: '{n} izbrani', other: '{n} izbranih' },
  },
};

const norm = (s) => s.replace(/\s+/g, ' ').trim();
const column = { de: 0, sl: 1 };

function pickLanguage() {
  const ok = (c) => LANGUAGES.some((l) => l.code === c);
  const param = new URLSearchParams(location.search).get('lang');
  if (ok(param)) return param;
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (ok(saved)) return saved;
  } catch { /* storage blocked */ }
  for (const l of navigator.languages || [navigator.language || '']) {
    const c = l.slice(0, 2).toLowerCase();
    if (ok(c)) return c;
  }
  return 'en';
}

export let lang = pickLanguage();
export const locale = () => LANGUAGES.find((l) => l.code === lang).locale;

/** The text in the current language, with {0}, {1} ... filled in. */
export function t(text, ...args) {
  let out = text;
  if (lang !== 'en') {
    const row = TEXT[text] || TEXT[norm(text)];
    if (row) out = row[column[lang]];
  }
  return out.replace(/\{(\d+)\}/g, (_, i) => String(args[i] ?? ''));
}

/** A number with its word: tn('parts', 3) gives "3 parts", "3 Teile", "3 deli". */
export function tn(key, n) {
  const forms = COUNTED[key][lang];
  const form = forms[new Intl.PluralRules(locale()).select(n)] || forms.other;
  return form.replace('{n}', n.toLocaleString(locale()));
}

// The English original of every text node and attribute, so that the page can
// be translated again after the language changes.
const originals = new WeakMap();
const ATTRIBUTES = ['title', 'placeholder', 'aria-label', 'data-title', 'data-text', 'content'];

/** Puts the current language into the static HTML of the page. */
export function translatePage(root = document.documentElement) {
  document.documentElement.lang = lang;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.parentElement.closest('script, style, [data-no-translate]')) continue;
    if (!originals.has(node)) {
      if (!TEXT[norm(node.data)] || !norm(node.data)) continue;
      originals.set(node, node.data);
    }
    const en = originals.get(node);
    const lead = en.match(/^\s*/)[0], trail = en.match(/\s*$/)[0];
    node.data = lang === 'en' ? en : lead + t(norm(en)) + trail;
  }
  for (const el of root.querySelectorAll(ATTRIBUTES.map((a) => `[${a}]`).join(','))) {
    if (el.closest('[data-no-translate]')) continue;
    let saved = originals.get(el);
    for (const a of ATTRIBUTES) {
      if (!el.hasAttribute(a)) continue;
      if (a === 'content' && el.getAttribute('name') !== 'description') continue;
      if (!saved) { saved = {}; originals.set(el, saved); }
      if (!(a in saved)) {
        if (!TEXT[norm(el.getAttribute(a))]) continue;
        saved[a] = el.getAttribute(a);
      }
      el.setAttribute(a, lang === 'en' ? saved[a] : t(norm(saved[a])));
    }
  }
}

/** Switches the language, remembers it and translates the page again. */
export function setLanguage(code) {
  lang = code;
  try { localStorage.setItem(STORAGE_KEY, code); } catch { /* storage blocked */ }
  const url = new URL(location.href);
  if (url.searchParams.has('lang')) {
    url.searchParams.set('lang', code);
    history.replaceState(null, '', url);
  }
  translatePage();
}
