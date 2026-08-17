"""Fenetre overlay always-on-top affichant transcript + reponse suggeree en direct.

Note d'implementation : la spec (section 5) evoque GTK4, mais son texte
fonctionnel (section 3.1) reclame `set_keep_above(True)`, qui est une API
GTK3 (`Gtk.Window`). GTK4 a retire ce controle de l'API publique (philosophie
Wayland : un client ne doit pas pouvoir s'imposer au-dessus des autres
fenetres). Comme l'exigence "always-on-top garanti" de la section 3.1 est le
coeur fonctionnel de l'overlay, ce module utilise donc **GTK3** (PyGObject),
seule des deux a offrir ce controle de maniere native. Voir le README pour la
limitation restante sous Wayland/GNOME (le hint est alors ignore par le
compositeur - X11 reste le mode fiable).
"""
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

SCREEN_SHARE_REMINDER = (
    "Rappel : si vous partagez votre ecran pendant l'appel, partagez une fenetre "
    "specifique plutot que l'ecran entier pour garder cette fenetre privee."
)


class OverlayWindow(Gtk.Window):
    def __init__(self, config: dict, on_manual_submit):
        super().__init__(title="Interview Assistant")
        self._on_manual_submit = on_manual_submit
        self.on_stop_requested = None

        ui_cfg = config.get("ui", {})
        self.set_default_size(350, 250)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_opacity(ui_cfg.get("opacity", 0.92))
        self.set_resizable(True)

        self._build_ui(ui_cfg.get("font_size", 14))
        self._position(ui_cfg.get("overlay_position", "top-right"))

        self.connect("key-press-event", self._on_key_press)
        self.connect("delete-event", self._on_delete)
        # Certains compositeurs Wayland reinitialisent le hint "keep above"
        # apres un changement de focus : on le reaffirme periodiquement.
        GLib.timeout_add_seconds(2, self._reassert_keep_above)

    def _build_ui(self, font_size: int):
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        root.set_border_width(6)
        self.add(root)

        self._reminder = Gtk.Label(label=SCREEN_SHARE_REMINDER)
        self._reminder.set_line_wrap(True)
        self._reminder.set_xalign(0)
        root.pack_start(self._reminder, False, False, 0)

        self._dismiss_btn = Gtk.Button(label="OK, compris")
        self._dismiss_btn.connect("clicked", self._dismiss_reminder)
        root.pack_start(self._dismiss_btn, False, False, 0)

        transcript_scroll = Gtk.ScrolledWindow()
        transcript_scroll.set_min_content_height(60)
        self._transcript_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD)
        self._transcript_view.override_font(Pango.FontDescription(f"Sans {max(font_size - 3, 9)}"))
        self._transcript_buffer = self._transcript_view.get_buffer()
        transcript_scroll.add(self._transcript_view)
        root.pack_start(transcript_scroll, True, True, 0)

        root.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

        answer_scroll = Gtk.ScrolledWindow()
        self._answer_view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD)
        self._answer_view.override_font(Pango.FontDescription(f"Sans {font_size}"))
        self._answer_buffer = self._answer_view.get_buffer()
        answer_scroll.add(self._answer_view)
        root.pack_start(answer_scroll, True, True, 0)

        self._entry = Gtk.Entry(placeholder_text="Question manuelle (Ctrl+I pour focus, Entree pour envoyer)")
        self._entry.connect("activate", self._on_entry_activate)
        root.pack_start(self._entry, False, False, 0)

    def _position(self, position: str):
        display = Gdk.Display.get_default()
        monitor = display.get_monitor(0)
        geo = monitor.get_geometry()
        width, height = self.get_default_size()
        margin = 20
        positions = {
            "top-right": (geo.x + geo.width - width - margin, geo.y + margin),
            "top-left": (geo.x + margin, geo.y + margin),
            "bottom-right": (geo.x + geo.width - width - margin, geo.y + geo.height - height - margin),
            "bottom-left": (geo.x + margin, geo.y + geo.height - height - margin),
        }
        x, y = positions.get(position, positions["top-right"])
        self.move(x, y)

    def _dismiss_reminder(self, *_args):
        self._reminder.hide()
        self._dismiss_btn.hide()

    def _reassert_keep_above(self):
        self.set_keep_above(True)
        return True  # GLib.SOURCE_CONTINUE

    def _on_key_press(self, _widget, event):
        ctrl = bool(event.state & Gdk.ModifierType.CONTROL_MASK)
        if ctrl and event.keyval in (Gdk.KEY_i, Gdk.KEY_I):
            self._entry.grab_focus()
            return True
        return False

    def _on_entry_activate(self, entry):
        text = entry.get_text().strip()
        if not text:
            return
        entry.set_text("")
        self._on_manual_submit(text)

    def _on_delete(self, *_args):
        if self.on_stop_requested:
            self.on_stop_requested()
        return False

    # -- API publique, thread-safe (appelable depuis le thread asyncio) --

    def append_transcript(self, text: str, final: bool = True):
        GLib.idle_add(self._append_transcript_impl, text, final)

    def _append_transcript_impl(self, text: str, final: bool):
        end = self._transcript_buffer.get_end_iter()
        marker = "" if final else " (...)"
        self._transcript_buffer.insert(end, text + marker + "\n")
        self._scroll_to_end(self._transcript_view)
        return False

    def start_answer(self):
        GLib.idle_add(self._start_answer_impl)

    def _start_answer_impl(self):
        end = self._answer_buffer.get_end_iter()
        self._answer_buffer.insert(end, "\n\n---\n")
        self._scroll_to_end(self._answer_view)
        return False

    def append_answer(self, delta: str):
        GLib.idle_add(self._append_answer_impl, delta)

    def _append_answer_impl(self, delta: str):
        end = self._answer_buffer.get_end_iter()
        self._answer_buffer.insert(end, delta)
        self._scroll_to_end(self._answer_view)
        return False

    def _scroll_to_end(self, view: Gtk.TextView):
        buf = view.get_buffer()
        view.scroll_to_iter(buf.get_end_iter(), 0.0, False, 0, 0)

    def toggle_visibility(self):
        """Bascule d'affichage - a appeler via GLib.idle_add depuis un autre thread (voir hotkeys.py)."""
        if self.get_visible():
            self.hide()
        else:
            self.show_all()
            self.set_keep_above(True)
        return False

    def quit_application(self):
        Gtk.main_quit()
        return False
