"""Decouverte des sources audio PulseAudio/PipeWire (via `pactl`).

Point cle du cahier des charges : on capture toujours le *monitor* d'une sortie
(le son de l'appel), jamais un microphone, sous peine de transcrire la propre
voix de l'utilisateur au lieu de celle de l'interlocuteur.
"""
import subprocess
import logging

logger = logging.getLogger(__name__)


def list_pactl_sources() -> list[dict]:
    try:
        output = subprocess.run(
            ["pactl", "list", "sources", "short"], capture_output=True, text=True, check=True
        ).stdout
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(
            "Impossible d'executer `pactl` - PulseAudio ou PipeWire (pipewire-pulse) est-il installe ?"
        ) from exc

    sources = []
    for line in output.strip().splitlines():
        parts = line.split("\t")
        if len(parts) >= 2:
            sources.append({"index": parts[0], "name": parts[1]})
    return sources


def list_monitor_sources() -> list[dict]:
    """Sources '.monitor' = sortie audio d'un peripherique, capturable comme une entree."""
    return [s for s in list_pactl_sources() if s["name"].endswith(".monitor")]


def get_default_sink_monitor() -> str:
    sink = subprocess.run(
        ["pactl", "get-default-sink"], capture_output=True, text=True, check=True
    ).stdout.strip()
    return f"{sink}.monitor"


def prompt_select_source() -> str:
    """Selection interactive au demarrage (utilisee quand aucune source n'est configuree)."""
    monitors = list_monitor_sources()
    if not monitors:
        raise RuntimeError(
            "Aucune source '.monitor' trouvee. Verifiez qu'un flux audio est actif "
            "et que PulseAudio/PipeWire expose bien les monitors (`pactl list sources short`)."
        )

    default = get_default_sink_monitor()
    print("Sources audio de sortie (monitor) disponibles :")
    for i, source in enumerate(monitors):
        marker = " (defaut)" if source["name"] == default else ""
        print(f"  [{i}] {source['name']}{marker}")

    choice = input(f"Choisissez un index (Entree pour le defaut: {default}) : ").strip()
    if not choice:
        return default
    return monitors[int(choice)]["name"]
