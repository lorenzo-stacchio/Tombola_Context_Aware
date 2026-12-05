# 🎲 Tombola Context-Aware

Una tombola **condivisa** da giocare in casa, il cui **stile grafico e i numeri cambiano in base alla casa**
in cui si gioca. Ogni "casa" è un semplice **file JSON** — scritto a mano o generato al volo da un LLM.

- **Zero dipendenze**: solo Python 3.9+ (libreria standard: `http.server` + `sqlite3`).
- **Collaborativa**: un PC fa da server, tutti gli altri (telefoni, tablet, TV) si collegano dal browser
  sulla stessa rete Wi‑Fi. Aggiornamenti in tempo reale (Server‑Sent Events).
- **Persistente**: lo stato (partite, estrazioni, cartelle, vincite, temi) è in un file SQLite (`tombola.db`).
- **Context-aware**: colori, font, sfondo, forma delle palline, ornamenti, "smorfia" (significato di ogni
  numero), intervallo dei numeri, forma delle cartelle, nomi dei premi, frasi lette a voce — tutto da JSON.
  Il tema si può **cambiare a partita in corso** e tutti i dispositivi si aggiornano all'istante.

## Avvio

```bash
python3 server.py            # porta 8000, database ./tombola.db
python3 server.py --port 9000 --db /percorso/tombola.db
```

Il server stampa l'indirizzo da aprire sugli altri dispositivi (es. `http://192.168.1.20:8000`).

## Hosting temporaneo su GitHub Codespaces

[![Apri in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/lorenzo-stacchio/tombola_context_aware)

1. Clicca il badge (o *Code → Codespaces → Create codespace*).
2. All'avvio il server parte da solo sulla porta 8000 e la porta viene resa **pubblica**:
   l'indirizzo `https://<nome-codespace>-8000.app.github.dev` si può condividere con gli ospiti.
   Se non è pubblica: pannello **PORTS** → tasto destro sulla 8000 → *Port Visibility* → *Public*.
3. Riavvio manuale, se serve: `bash .devcontainer/start.sh` (log in `/tmp/tombola.log`).

Il Codespace si ferma dopo un periodo di inattività (di default 30 min): è un hosting "momentaneo".
Il database vive dentro il Codespace e resta finché il Codespace non viene eliminato.

## Come si gioca

1. Chi ospita apre la pagina, sceglie il tema della casa e **crea la partita** → diventa il *banditore*
   (il permesso è salvato nel suo browser).
2. Condivide il link della partita; ognuno inserisce il nome e prende 1–6 cartelle.
3. Il banditore preme **Estrai!** (o *Automatico*). Il numero viene letto a voce con la frase del tema,
   le cartelle si segnano da sole e i premi (ambo, terno, … tombola) vengono assegnati automaticamente.
4. Dal pannello del banditore si può **cambiare tema al volo**, annullare l'ultima estrazione, azzerare.

## Temi (file di configurazione)

I temi stanno in `themes/*.json` (caricati all'avvio) e si possono aggiungere/aggiornare **a runtime**:

- dal pulsante **🎨 Temi** (incolla il JSON o carica un file; i blocchi ``` degli LLM sono tollerati);
- via API: `curl -X POST http://localhost:8000/api/themes -H 'Content-Type: application/json' -d @mio-tema.json`

Se l'`id` esiste già il tema viene aggiornato e **le partite che lo usano cambiano subito stile**.
Questo rende facile un flusso in cui un altro modello genera/aggiorna il tema in base al contesto.

Esempio minimo:

```json
{
  "id": "casa-rossi",
  "name": "Tombola di Casa Rossi",
  "labels": { "1": { "text": "Papà sul divano", "emoji": "🛋️" } },
  "style": { "colors": { "primary": "#0a7", "accent": "#fc0" }, "ornaments": ["🏠"] }
}
```

Tutti i campi: vedi [`docs/theme.schema.json`](docs/theme.schema.json) (servito anche su `/api/schema`).
Temi inclusi: `classica-napoletana` (smorfia tradizionale), `casa-nonna`, `casa-spaziale`
(numeri 1–50, cartelle 3×5 con 3 numeri per riga, premi rinominati).

### Generare un tema con un LLM

[`docs/PROMPT_LLM.md`](docs/PROMPT_LLM.md) è un prompt pronto (copiabile anche dal pulsante
**🤖 Copia prompt per LLM**): descrivi la casa, incollalo in un LLM e incolla il JSON ottenuto nell'editor.

## API

| Metodo | Percorso | Descrizione |
|---|---|---|
| GET | `/api/themes`, `/api/themes/{id}` | elenco / dettaglio temi |
| POST | `/api/themes` | crea o aggiorna un tema (validato) |
| GET/POST | `/api/games` | elenco / crea partita `{theme_id, name?}` → `{id, host_token}` |
| GET | `/api/games/{id}` | stato completo |
| GET | `/api/games/{id}/events` | stream SSE dello stato |
| POST | `/api/games/{id}/players` | `{name, cards}` → `{player_id}` |
| GET | `/api/players/{id}` | cartelle del giocatore |
| POST | `/api/games/{id}/draw` · `undo` · `reset` · `theme` | azioni del banditore (`host_token` richiesto) |

## Note

- Cambiare tema a partita iniziata è permesso solo se numeri e forma cartella sono uguali
  (altrimenti va prima azzerata; le cartelle vengono rigenerate).
- La voce usa la Web Speech API del browser (🔊/🔇 in alto). `fontUrl` richiede internet.
- Il server è pensato per la rete di casa: non esporlo su Internet così com'è.
