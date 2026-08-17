"""Client STT streaming via l'API Deepgram (voir stt/base.py pour l'interface commune).

Ecrit contre deepgram-sdk >= 7 : le websocket streaming est expose via
`AsyncDeepgramClient().listen.v1.connect(...)`, un gestionnaire de contexte
async qui cede un `AsyncV1SocketClient` (evenements `on(EventType.MESSAGE, ...)`
+ `start_listening()`, envoi audio via `send_media()`). Les generations plus
anciennes du SDK (API `asynclive` / `LiveOptions`) ne sont pas compatibles.
On entre/sort le gestionnaire de contexte manuellement (`__aenter__`/`__aexit__`)
pour coller a l'interface commune connect()/send_audio()/transcripts()/close().
"""
import asyncio
import time

from deepgram import AsyncDeepgramClient
from deepgram.core.events import EventType
from deepgram.listen.v1.types.listen_v1results import ListenV1Results

from .base import STTClient, TranscriptEvent


class DeepgramSTT(STTClient):
    def __init__(self, api_key: str, language: str = "fr", sample_rate: int = 16000):
        self._client = AsyncDeepgramClient(api_key=api_key)
        self._connect_cm = None
        self._socket = None
        self._listen_task: asyncio.Task | None = None
        self._queue: asyncio.Queue[TranscriptEvent] = asyncio.Queue()
        self.language = language
        self.sample_rate = sample_rate

    async def connect(self):
        self._connect_cm = self._client.listen.v1.connect(
            model="nova-3",
            language=self.language,
            encoding="linear16",
            sample_rate=self.sample_rate,
            channels=1,
            interim_results=True,
            smart_format=True,
            endpointing=700,
        )
        self._socket = await self._connect_cm.__aenter__()
        self._socket.on(EventType.MESSAGE, self._on_message)
        self._listen_task = asyncio.ensure_future(self._socket.start_listening())

    def _on_message(self, message):
        if not isinstance(message, ListenV1Results):
            return  # Metadata / SpeechStarted / UtteranceEnd : rien a transcrire
        alt = message.channel.alternatives[0]
        if not alt.transcript:
            return
        self._queue.put_nowait(
            TranscriptEvent(text=alt.transcript, is_final=bool(message.is_final), timestamp=time.time())
        )

    async def send_audio(self, chunk: bytes):
        if self._socket is None:
            raise RuntimeError("Connexion Deepgram non initialisee - appelez connect() d'abord")
        await self._socket.send_media(chunk)

    async def transcripts(self):
        while True:
            yield await self._queue.get()

    async def close(self):
        if self._listen_task is not None:
            self._listen_task.cancel()
            self._listen_task = None
        if self._connect_cm is not None:
            await self._connect_cm.__aexit__(None, None, None)
            self._connect_cm = None
        self._socket = None
