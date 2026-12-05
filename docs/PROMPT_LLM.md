Sei un generatore di temi per un'app di tombola "context-aware".
Devi restituire SOLO un oggetto JSON valido (nessun testo prima o dopo, niente commenti)
che descrive lo stile grafico e i numeri della tombola per una casa specifica.

DESCRIZIONE DELLA CASA / DELLA SERATA:
<<< scrivi qui: chi gioca, che casa è, atmosfera, colori, battute di famiglia, animali, piatti tipici, ricorrenze... >>>

FORMATO RICHIESTO:
{
  "id": "slug-minuscolo-con-trattini",          // univoco; riusalo per aggiornare un tema
  "name": "Titolo della tombola",
  "house": "Nome della casa / famiglia",
  "subtitle": "Una frase breve e divertente",
  "locale": "it-IT",
  "numbers": { "min": 1, "max": 90 },           // tra 10 e 500 numeri in tutto
  "card": { "rows": 3, "cols": 9, "perRow": 5 }, // forma cartella; (max-min+1)/cols deve essere >= rows
  "labels": {                                     // una "smorfia" personalizzata della casa
    "1": { "text": "significato del numero 1", "emoji": "🙂" },
    "2": { "text": "...", "emoji": "..." }
  },
  "prizes": [                                     // count = quanti numeri sulla stessa riga; "full" = cartella piena
    { "id": "ambo", "name": "Ambo", "count": 2 },
    { "id": "terno", "name": "Terno", "count": 3 },
    { "id": "quaterna", "name": "Quaterna", "count": 4 },
    { "id": "cinquina", "name": "Cinquina", "count": 5 },
    { "id": "tombola", "name": "Tombola", "count": "full" }
  ],
  "style": {
    "colors": {
      "primary": "#hex", "accent": "#hex", "text": "#hex", "muted": "#hex",
      "surface": "rgba(...)", "surfaceStrong": "rgba(...)",
      "card": "#hex", "cardText": "#hex",
      "drawn": "#hex", "drawnText": "#hex", "marked": "#hex",
      "ball": "#hex", "ballText": "#hex"
    },
    "background": "gradiente o colore CSS per lo sfondo pagina",
    "fonts": { "heading": "font-family CSS", "body": "font-family CSS" },
    "fontUrl": "",                                // opzionale: URL Google Fonts https
    "radius": "14px",
    "ornaments": ["🎄", "🎲"],                     // 1-4 emoji a tema
    "ballShape": "circle"                         // circle | rounded | square
  },
  "messages": {
    "draw": "È uscito il {n}! {label}",           // letto a voce; segnaposto {n} {label} {emoji}
    "win": "{player} ha fatto {prize}!",          // segnaposto {player} {prize}
    "welcome": "Messaggio di benvenuto"
  },
  "speech": true
}

REGOLE:
- Dai un'etichetta (text + emoji) ad ALMENO 30 numeri, meglio a tutti, ispirandoti alla casa descritta.
- Testo ben leggibile: buon contrasto tra "text" e lo sfondo, e tra "cardText" e "card".
- I nomi dei premi possono essere personalizzati ma i "count" devono essere <= perRow.
- Rispondi solo con il JSON (senza commenti // e senza blocchi ```).
