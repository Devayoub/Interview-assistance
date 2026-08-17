"""STT 100% local via faster-whisper (optionnel, v2 - voir section 11.7 de la spec).

Contrairement au backend streaming cloud (Deepgram), ce n'est pas un vrai flux
mot-a-mot : l'audio est accumule par fenetres de `chunk_duration` secondes puis
transcrit en un bloc. La latence percue est donc de l'ordre de la duree de la
fenetre plutot que quasi-instantanee. Necessite l'extra `whisper-local`
(`pip install -e ".[whisper-local]"`).
"""
import asyncio
import time

import numpy as np

from .base import STTClient, TranscriptEvent


class WhisperLocalSTT(STTClient):
    def __init__(self, language: str = "fr", chunk_duration: float = 4.0,
                 sample_rate: int = 16000, model_size: str = "small"):
        self.language = language
        self.sample_rate = sample_rate
        self._model_size = model_size
        self._buffer = bytearray()
        self._bytes_per_chunk = int(sample_rate * chunk_duration) * 2  # int16 mono = 2 octets/echantillon
        self._queue: asyncio.Queue[TranscriptEvent] = asyncio.Queue()
        self._model = None
        self._pending_tasks: set[asyncio.Task] = set()

    async def connect(self):
        from faster_whisper import WhisperModel  # import tardif : dependance optionnelle

        loop = asyncio.get_running_loop()
        self._model = await loop.run_in_executor(
            None, lambda: WhisperModel(self._model_size, device="cpu", compute_type="int8")
        )

    async def send_audio(self, chunk: bytes):
        self._buffer.extend(chunk)
        if len(self._buffer) < self._bytes_per_chunk:
            return
        audio_bytes = bytes(self._buffer[: self._bytes_per_chunk])
        del self._buffer[: self._bytes_per_chunk]
        task = asyncio.ensure_future(self._transcribe(audio_bytes))
        self._pending_tasks.add(task)
        task.add_done_callback(self._pending_tasks.discard)

    async def _transcribe(self, audio_bytes: bytes):
        loop = asyncio.get_running_loop()
        audio_array = np.frombuffer(audio_bytes, dtype=np.int16).astype(np.float32) / 32768.0

        def _run():
            segments, _info = self._model.transcribe(audio_array, language=self.language)
            return " ".join(seg.text.strip() for seg in segments).strip()

        text = await loop.run_in_executor(None, _run)
        if text:
            await self._queue.put(TranscriptEvent(text=text, is_final=True, timestamp=time.time()))

    async def transcripts(self):
        while True:
            yield await self._queue.get()

    async def close(self):
        for task in list(self._pending_tasks):
            task.cancel()
        self._buffer.clear()
