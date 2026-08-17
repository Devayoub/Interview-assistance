"""Raccourci clavier global (masquage/affichage rapide de l'overlay - section 3.3 de la spec).

Sous X11, `pynput` capte les raccourcis globaux de maniere fiable. Sous
Wayland (notamment GNOME/Mutter), le modele de securite du compositeur
restreint fortement l'ecoute clavier hors-application : le raccourci peut ne
pas se declencher. C'est une limitation de la plateforme, pas de ce code -
voir le README pour la recommandation (session X11) si ce raccourci est
indispensable.
"""
from pynput import keyboard


class GlobalHotkeys:
    def __init__(self, combo: str, callback):
        self._listener = keyboard.GlobalHotKeys({combo: callback})

    def start(self):
        self._listener.start()

    def stop(self):
        self._listener.stop()
