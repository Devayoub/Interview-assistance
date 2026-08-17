"""Point d'entree : orchestration audio -> STT -> detection de question -> LLM -> overlay.

Le pipeline (I/O reseau + audio) tourne dans une boucle asyncio sur un thread
dedie ; l'overlay GTK tourne sur le thread principal (obligatoire pour GTK).
Les deux communiquent via GLib.idle_add (thread -> UI) et
loop.call_soon_threadsafe (UI -> thread asyncio).
"""
import argparse
import asyncio
import logging
import os
import signal
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv

from src import config as config_module
from src.audio import device_utils
from src.audio.capture import AudioCapture
from src.llm.client import LLMClient
from src.llm.prompts import build_system_prompt
from src.question_detection.detector import is_probable_question
from src.storage.context_loader import load_context
from src.storage.session_store import SessionStore
from src.stt.deepgram_client import DeepgramSTT
from src.vision.screen_capture import capture_screen

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("interview_assistant")


def parse_args():
    parser = argparse.ArgumentParser(description="Assistant IA personnel pour entretiens")
    parser.add_argument("--no-ui", action="store_true", help="Mode CLI pur, sans fenetre overlay (debug)")
    parser.add_argument("--silent", action="store_true", help="Transcript uniquement, desactive les appels LLM")
    parser.add_argument("--device", default=None, help="Nom (ou fragment) de la source audio pactl a capturer")
    parser.add_argument("--lang", default=None, help="Langue STT (ex: fr, en) - surcharge la config")
    parser.add_argument("--config", default=None, help="Chemin vers un fichier de config alternatif")
    return parser.parse_args()


class Orchestrator:
    def __init__(self, config: dict, args: argparse.Namespace):
        self.config = config
        self.args = args
        self.overlay = None
        self.silent = args.silent or not config["llm"].get("auto_answer", True)
        self.manual_queue: asyncio.Queue[str] = asyncio.Queue()

        self._stop_event = asyncio.Event()
        self.capture: AudioCapture | None = None
        self.stt = None
        self.llm: LLMClient | None = None
        self.session: SessionStore | None = None
        self._system_prompt = ""

    async def setup(self):
        openai_key = os.environ.get("OPENAI_API_KEY")
        if not openai_key:
            raise RuntimeError("OPENAI_API_KEY manquant - copiez .env.example vers .env et renseignez la cle.")

        device_name = self.args.device or self.config["audio"].get("source_device")
        if not device_name:
            if sys.stdin.isatty():
                device_name = device_utils.prompt_select_source()
            else:
                device_name = device_utils.get_default_sink_monitor()
                logger.info("Mode non-interactif : utilisation du monitor par defaut %s", device_name)
        logger.info(
            "Source audio capturee : %s (si ce n'est pas la bonne sortie, relancez avec --device <nom>)",
            device_name,
        )

        language = self.args.lang or self.config["stt"].get("language", "fr")

        documents_dir = Path(self.config["storage"]["documents_dir"]).expanduser()
        context = load_context(documents_dir)
        if not context:
            logger.warning("Aucun document trouve dans %s - les reponses ne seront pas personnalisees.", documents_dir)
        self._system_prompt = build_system_prompt(context)

        self.capture = AudioCapture(device_name)
        await self.capture.start()

        if self.config["stt"]["provider"] == "whisper_local":
            from src.stt.whisper_local import WhisperLocalSTT

            self.stt = WhisperLocalSTT(
                language=language, chunk_duration=self.config["audio"]["chunk_duration_seconds"]
            )
        else:
            deepgram_key = os.environ.get("DEEPGRAM_API_KEY")
            if not deepgram_key:
                raise RuntimeError("DEEPGRAM_API_KEY manquant - copiez .env.example vers .env et renseignez la cle.")
            self.stt = DeepgramSTT(deepgram_key, language=language)
        await self.stt.connect()
        logger.info("STT connecte (provider=%s, langue=%s)", self.config["stt"]["provider"], language)

        self.llm = LLMClient(
            openai_key,
            model=self.config["llm"]["model"],
            max_context_messages=self.config["llm"]["max_context_messages"],
            question_detection_model=self.config["llm"].get("question_detection_model", "gpt-4o-mini"),
        )
        self.question_detection_fallback = self.config["llm"].get("question_detection_fallback", True)

        sessions_dir = Path(self.config["storage"]["sessions_dir"]).expanduser()
        self.session = SessionStore(sessions_dir)
        logger.info("Session demarree -> %s", self.session.path)

    async def run(self):
        await self.setup()
        tasks = [
            asyncio.create_task(self._pump_audio()),
            asyncio.create_task(self._consume_transcripts()),
            asyncio.create_task(self._consume_manual_input()),
        ]
        await self._stop_event.wait()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._shutdown()

    async def _pump_audio(self):
        try:
            async for chunk in self.capture.chunks():
                try:
                    await self.stt.send_audio(chunk)
                except Exception:
                    logger.exception("Erreur d'envoi audio vers le STT, tentative de reconnexion")
                    await self._reconnect_stt()
        except asyncio.CancelledError:
            pass

    async def _reconnect_stt(self):
        for attempt in range(3):
            try:
                await self.stt.close()
            except Exception:
                pass
            try:
                await self.stt.connect()
                logger.info("Reconnexion STT reussie")
                return
            except Exception:
                logger.warning("Reconnexion STT echouee (tentative %d/3)", attempt + 1)
                await asyncio.sleep(2**attempt)
        logger.error("Impossible de se reconnecter au STT apres plusieurs tentatives")

    async def _consume_transcripts(self):
        try:
            async for event in self.stt.transcripts():
                if not event.text.strip():
                    continue
                self._emit_transcript(event.text, event.is_final)
                if not event.is_final:
                    continue
                logger.info("Transcript final : %s", event.text)
                self.session.log("transcript", text=event.text)
                if self.silent:
                    continue
                if is_probable_question(event.text):
                    logger.info("Question detectee (heuristique) -> appel LLM")
                    await self._answer(event.text)
                elif self.question_detection_fallback:
                    try:
                        if await self.llm.classify_is_question(event.text):
                            logger.info("Question detectee (fallback LLM) -> appel LLM")
                            await self._answer(event.text)
                    except Exception:
                        logger.exception("Echec de la classification LLM fallback, segment ignore")
        except asyncio.CancelledError:
            pass

    async def _consume_manual_input(self):
        try:
            while True:
                question = await self.manual_queue.get()
                logger.info("Question manuelle recue : %s", question)
                await self._answer(question, manual=True)
        except asyncio.CancelledError:
            pass

    async def _answer(self, question: str, manual: bool = False):
        self.session.log("question", text=question, manual=manual)
        self._emit_answer_start()
        full = ""
        try:
            async for delta in self.llm.stream_answer(self._system_prompt, question):
                full += delta
                self._emit_answer_delta(delta)
            logger.info("Reponse LLM generee (%d caracteres)", len(full))
        except Exception:
            logger.exception("Echec de generation de reponse")
            self._emit_answer_delta("\n[Erreur : impossible de generer une reponse, voir logs]")
        self.session.log("answer", text=full, manual=manual)

    async def analyze_screen(self):
        """Capture l'ecran a la demande et demande au LLM d'y repondre (aide QCM affiche a l'ecran)."""
        logger.info("Capture d'ecran demandee (aide QCM)")
        try:
            image_bytes = await capture_screen()
        except Exception:
            logger.exception("Echec de la capture d'ecran")
            self._emit_answer_start()
            self._emit_answer_delta("\n[Erreur : capture d'ecran impossible (gnome-screenshot installe ?), voir logs]")
            return

        self._emit_answer_start()
        full = ""
        try:
            async for delta in self.llm.stream_screen_answer(self._system_prompt, image_bytes):
                full += delta
                self._emit_answer_delta(delta)
            logger.info("Analyse d'ecran terminee (%d caracteres)", len(full))
        except Exception:
            logger.exception("Echec d'analyse de la capture d'ecran")
            self._emit_answer_delta("\n[Erreur : impossible d'analyser la capture, voir logs]")
            return
        self.session.log("screen_answer", text=full)

    def stop(self):
        self._stop_event.set()

    async def _shutdown(self):
        logger.info("Arret de la session en cours...")
        if self.capture:
            await self.capture.stop()
        if self.stt:
            await self.stt.close()
        if self.session:
            try:
                summary = await self.llm.summarize(self.session.transcript_text())
                self.session.log("summary", text=summary)
                logger.info("Resume de session :\n%s", summary)
            except Exception:
                logger.exception("Impossible de generer le resume de session")
            self.session.close()

    def _emit_transcript(self, text: str, final: bool):
        if self.overlay:
            self.overlay.append_transcript(text, final=final)
        else:
            print(f"[transcript{'*' if final else ''}] {text}")

    def _emit_answer_start(self):
        if self.overlay:
            self.overlay.start_answer()
        else:
            print("[reponse] ", end="", flush=True)

    def _emit_answer_delta(self, delta: str):
        if self.overlay:
            self.overlay.append_answer(delta)
        else:
            print(delta, end="", flush=True)


def main():
    load_dotenv()
    args = parse_args()
    config = config_module.load_config(args.config)

    loop = asyncio.new_event_loop()
    orchestrator = Orchestrator(config, args)

    overlay = None
    if not args.no_ui:
        from src.ui.overlay import OverlayWindow

        def on_manual_submit(text: str):
            loop.call_soon_threadsafe(orchestrator.manual_queue.put_nowait, text)

        overlay = OverlayWindow(config, on_manual_submit=on_manual_submit)
        orchestrator.overlay = overlay

    def run_pipeline():
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(orchestrator.run())
        except Exception:
            logger.exception("Erreur fatale dans le pipeline")
        finally:
            if overlay:
                from gi.repository import GLib

                GLib.idle_add(overlay.quit_application)

    worker = threading.Thread(target=run_pipeline, name="pipeline", daemon=True)

    def request_shutdown(*_args):
        loop.call_soon_threadsafe(orchestrator.stop)

    signal.signal(signal.SIGINT, request_shutdown)

    if overlay:
        from gi.repository import GLib, Gtk

        from src.ui.hotkeys import GlobalHotkeys

        overlay.on_stop_requested = request_shutdown
        overlay.connect("destroy", lambda *_: (request_shutdown(), Gtk.main_quit()))

        def trigger_screen_analysis():
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(orchestrator.analyze_screen()))

        hotkeys = GlobalHotkeys(
            config["hotkeys"]["toggle_overlay"], lambda: GLib.idle_add(overlay.toggle_visibility)
        )
        screen_hotkeys = GlobalHotkeys(config["hotkeys"]["analyze_screen"], trigger_screen_analysis)
        hotkeys.start()
        screen_hotkeys.start()

        worker.start()
        overlay.show_all()
        Gtk.main()
        hotkeys.stop()
        screen_hotkeys.stop()
    else:
        worker.start()
        worker.join()

    loop.call_soon_threadsafe(loop.stop)
    worker.join(timeout=10)


if __name__ == "__main__":
    main()
