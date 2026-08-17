# Interview Assistant

Assistant IA personnel pour entretiens en visio : capture l'audio système de
l'appel (Zoom / Google Meet / Teams), transcrit en temps réel, détecte les
questions posées, et affiche une réponse suggérée dans une fenêtre discrète
toujours au premier plan.

Usage strictement personnel, mono-utilisateur, exécution locale sur Ubuntu.

## Prérequis système (Ubuntu)

```bash
sudo apt install python3-gi gir1.2-gtk-3.0 python3-dev libgirepository1.0-dev \
                  pkg-config libcairo2-dev pulseaudio-utils gnome-screenshot
```

- `python3-gi` / `gir1.2-gtk-3.0` : GTK3 + bindings Python, requis pour
  l'overlay (voir la note sur GTK3 vs GTK4 plus bas).
- `pulseaudio-utils` fournit `pactl` et `parec`, utilisés pour lister les
  sources et capturer l'audio (aussi présent nativement si vous êtes sous
  PipeWire avec `pipewire-pulse`, standard sur Ubuntu 22.04+). La capture
  passe par `parec` plutôt que par une lib Python (`sounddevice`/PortAudio) :
  PortAudio n'expose pas toujours chaque source Pulse individuellement selon
  la machine, ce qui rendait la sélection par nom peu fiable.
- `gnome-screenshot` : capture d'écran à la demande pour l'aide aux QCM
  affichés à l'écran (voir plus bas). Fonctionne aussi bien sous X11 que sous
  Wayland/GNOME (passe par le portail `xdg-desktop-portal`), contrairement à
  des outils propres à un compositeur (`grim`, etc.).

Le venv Python doit voir les paquets système pour que PyGObject fonctionne :

```bash
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e .
# Optionnel : STT 100% local sans dépendance réseau (v2)
pip install -e ".[whisper-local]"
```

## Configuration

```bash
cp .env.example .env
```

Renseignez dans `.env` :
- `OPENAI_API_KEY` — clé API OpenAI (génération des réponses).
- `DEEPGRAM_API_KEY` — clé API Deepgram (transcription streaming), inutile si
  vous utilisez `stt.provider: whisper_local`.

Réglages par défaut : [config/default_config.yaml](config/default_config.yaml).
Vous pouvez surcharger n'importe quelle valeur sans toucher au repo en créant
`~/.interview-assistant/config.yaml` (fusion superficielle sur le défaut), ou
en passant `--config <chemin>`.

Déposez votre CV et vos notes de préparation dans `~/.interview-assistant/documents/`
(créé au premier lancement si besoin — ou ajustez `storage.documents_dir` pour
pointer ailleurs, par exemple vers `documents/` dans le repo). Formats
supportés : `.md` (Markdown, lu tel quel) et `.docx` (Word, texte des
paragraphes extrait via `python-docx` — pas de tableaux/mise en forme). Tout
autre format (PDF, `.txt`...) est ignoré silencieusement. Le contenu est
injecté tel quel dans le prompt système : pas de découpage, pas de recherche
vectorielle, juste le texte complet — gardez l'ensemble raisonnablement
concis puisqu'il est renvoyé à chaque question.

## Lancement

```bash
./run.sh
# ou, une fois installé :
interview-assistant
```

Au démarrage, si aucune source audio n'est configurée, l'app liste les
sources `*.monitor` disponibles (`pactl list sources short`) et vous laisse
choisir. **Choisissez toujours un monitor (sortie), jamais un micro** — sinon
l'app transcrit votre propre voix au lieu de celle de l'interlocuteur.

Options utiles :
- `--no-ui` : mode CLI pur (transcript + réponses dans le terminal), pratique
  pour valider la capture audio et le STT avant de brancher l'UI.
- `--silent` : désactive les appels LLM, n'affiche que le transcript (debug
  sans consommer d'appels API).
- `--device <nom ou fragment>` : force la source audio au lieu du prompt
  interactif.
- `--lang fr|en` : langue de transcription.

## Raccourcis clavier

- `Ctrl+Shift+H` (global) : masque/affiche instantanément l'overlay — utile
  si vous devez partager l'écran entier (ex. exercice de coding).
- `Ctrl+Shift+Q` (global) : capture l'écran et demande au LLM d'y répondre —
  utile pour un QCM affiché visuellement (pas dicté à voix haute). Voir
  ci-dessous pour ce que ça implique côté confidentialité.
- `Ctrl+I` (overlay focus) : place le curseur dans le champ de question
  manuelle.

### QCM affichés à l'écran (`Ctrl+Shift+Q`)

Le pipeline audio ne voit que ce qui se dit, pas ce qui s'affiche. Pour un
QCM écrit (test technique, quiz dans une UI), `Ctrl+Shift+Q` prend une
capture d'écran **plein écran** via `gnome-screenshot` et l'envoie à OpenAI
(modèle `gpt-4o`, capable de lire une image) avec pour instruction
d'identifier la question, les options, et de désigner la bonne réponse. La
réponse s'affiche en streaming dans le même panneau que les réponses vocales.

C'est volontairement **à la demande uniquement**, pas une capture
périodique : une capture régulière coûterait des appels API en continu et
enverrait le contenu de votre écran à OpenAI sans raison. Gardez à l'esprit
que chaque appui envoie l'écran **entier** (pas seulement la fenêtre du
QCM) — fermez les fenêtres contenant des informations sensibles avant
d'appuyer si besoin.

## Partage d'écran : ce que l'overlay peut garantir (et ce qu'il ne peut pas)

Sur Linux il n'existe **pas** d'équivalent fiable à `NSWindowSharingType.none`
(macOS) ou `SetWindowDisplayAffinity` (Windows) pour exclure une fenêtre
d'une capture d'écran. Le comportement dépend de la façon dont vous partagez
dans Zoom/Meet/Teams :

| Mode de partage | Overlay visible par l'interlocuteur ? |
|---|---|
| Partage d'une **fenêtre spécifique** (ex. navigateur, VS Code) | ❌ Non |
| Partage de **l'écran entier** | ⚠️ Oui |

**Partagez toujours une fenêtre spécifique plutôt que l'écran entier.** L'app
affiche un rappel ponctuel à ce sujet au démarrage de chaque session. Pour
les moments où le partage plein écran est inévitable, utilisez
`Ctrl+Shift+H` pour masquer l'overlay le temps du partage.

## Always-on-top : limitation X11 vs Wayland

L'overlay utilise **GTK3** (pas GTK4) précisément parce que
`Gtk.Window.set_keep_above()` — le mécanisme qui garantit l'affichage
au-dessus de Zoom/Meet/Teams — a été retiré de l'API publique GTK4. Wayland
part du principe qu'un client ne doit pas pouvoir s'imposer au-dessus des
autres fenêtres pour des raisons de sécurité, et GTK4 s'y conforme
strictement ; GTK3 conserve encore ce contrôle.

En pratique :
- **Session X11** : `set_keep_above` fonctionne de façon fiable, l'overlay
  reste au premier plan même après un changement de focus vers l'app de
  visio (le code le réaffirme toutes les 2 secondes par précaution).
- **Session Wayland (GNOME/Mutter par défaut sur Ubuntu récent)** : le hint
  est généralement ignoré par le compositeur. Le raccourci clavier global
  (`Ctrl+Shift+H`, via `pynput`) peut également être restreint par Wayland
  hors de la fenêtre active.

**Recommandation** : si l'always-on-top fiable est important pour vous,
lancez une session **"Ubuntu sur Xorg"** depuis l'écran de connexion (icône
d'engrenage en bas à droite) plutôt qu'une session Wayland.

## Sessions et historique

Chaque session est journalisée en JSONL dans `storage.sessions_dir` (par
défaut `~/.interview-assistant/sessions/`), un événement par ligne
(`transcript`, `question`, `answer`, `screen_answer`, `summary`). À l'arrêt (`Ctrl+C` ou
fermeture de la fenêtre), un résumé de session est généré via un dernier
appel LLM et journalisé.

## Structure du projet

```
interview-assistant/
├── config/default_config.yaml   # réglages par défaut
├── src/
│   ├── config.py                 # chargement + fusion config
│   ├── main.py                   # orchestration (thread asyncio + boucle GTK)
│   ├── audio/                    # capture du monitor PulseAudio/PipeWire
│   ├── stt/                      # Deepgram (streaming) ou faster-whisper (local)
│   ├── question_detection/       # heuristique de détection de question
│   ├── llm/                      # client OpenAI streaming + prompts
│   ├── ui/                       # overlay GTK3 + raccourci global
│   ├── storage/                  # chargement CV/docs + journal JSONL
│   └── vision/                   # capture d'écran à la demande (aide QCM visuels)
├── documents/                    # votre CV/notes en Markdown (gitignored)
└── sessions/                     # historique JSONL (gitignored)
```

## Limites connues

- La détection de question est une heuristique simple (ponctuation + mots
  interrogatifs FR/EN) — pas un modèle NLP dédié. Une réponse générée sur un
  segment qui n'était pas vraiment une question reste inoffensive.
- Le backend `whisper_local` transcrit par fenêtres de plusieurs secondes
  (pas un vrai flux mot-à-mot) : latence plus élevée que Deepgram.
- Aucune clé API n'est en dur dans le code ; `documents/` et `sessions/`
  sont gitignorés car ils contiennent des données personnelles.
