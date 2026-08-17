"""Capture audio en continu depuis une source PulseAudio/PipeWire (monitor de sortie).

Implementation via `parec` (paquet `pulseaudio-utils`, deja un prerequis
systeme du projet) plutot que `sounddevice`/PortAudio : selon la machine,
PortAudio n'expose pas forcement chaque source Pulse individuellement (host
API ALSA au lieu de Pulse, noms de peripheriques qui ne correspondent pas aux
noms `pactl`), ce qui rend la selection par nom peu fiable en pratique.
`parec --device=<nom>` cible directement la source Pulse/PipeWire demandee,
sans ambiguite de correspondance de noms entre deux systemes differents.
"""
import asyncio
import logging

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
CHANNELS = 1
CHUNK_BYTES = 2048  # ~64ms a 16kHz mono 16 bits : assez petit pour un streaming STT reactif


class AudioCapture:
    def __init__(self, device_name: str, samplerate: int = SAMPLE_RATE, channels: int = CHANNELS):
        self.device_name = device_name
        self.samplerate = samplerate
        self.channels = channels
        self._process: asyncio.subprocess.Process | None = None

    async def start(self):
        self._process = await asyncio.create_subprocess_exec(
            "parec",
            f"--device={self.device_name}",
            "--format=s16le",
            f"--rate={self.samplerate}",
            f"--channels={self.channels}",
            "--raw",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        logger.info("Capture audio demarree via parec sur '%s'", self.device_name)
        asyncio.ensure_future(self._log_stderr())

    async def _log_stderr(self):
        if self._process is None or self._process.stderr is None:
            return
        async for line in self._process.stderr:
            logger.warning("parec: %s", line.decode(errors="replace").strip())

    async def stop(self):
        if self._process is not None and self._process.returncode is None:
            self._process.terminate()
            try:
                await asyncio.wait_for(self._process.wait(), timeout=5)
            except asyncio.TimeoutError:
                self._process.kill()
        self._process = None

    async def chunks(self):
        """Async generator de chunks PCM16 mono bruts, jusqu'a stop()."""
        if self._process is None or self._process.stdout is None:
            return
        stdout = self._process.stdout
        while True:
            chunk = await stdout.read(CHUNK_BYTES)
            if not chunk:
                break
            yield chunk
