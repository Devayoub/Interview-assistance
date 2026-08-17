"""Capture d'ecran ponctuelle, a la demande, pour l'aide aux QCM affiches a l'ecran.

Utilise `gnome-screenshot`, qui passe correctement par le portail
xdg-desktop-portal sous Wayland/GNOME (standard sur Ubuntu recent) comme sous
X11 - contrairement a des outils specifiques a un compositeur (ex. `grim`,
wlroots uniquement). Pas de capture periodique : uniquement sur raccourci
clavier, pour eviter le cout et le bruit d'appels API inutiles, et parce
qu'envoyer regulierement le contenu de l'ecran a une API externe serait plus
intrusif que necessaire pour un usage ponctuel (voir README pour la note de
confidentialite : l'ecran entier est envoye a OpenAI au moment de l'appui).
"""
import asyncio
import tempfile
from pathlib import Path


async def capture_screen() -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "capture.png"
        proc = await asyncio.create_subprocess_exec(
            "gnome-screenshot", "-f", str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await proc.communicate()
        if proc.returncode != 0 or not path.exists():
            raise RuntimeError(
                "Capture d'ecran echouee (gnome-screenshot) : "
                f"{stderr.decode(errors='replace').strip()}"
            )
        return path.read_bytes()
