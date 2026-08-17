"""Interface commune pour les backends STT (Deepgram, Whisper local, ...)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class TranscriptEvent:
    text: str
    is_final: bool
    timestamp: float


class STTClient(ABC):
    @abstractmethod
    async def connect(self):
        """Etablit la connexion streaming / charge le modele local."""

    @abstractmethod
    async def send_audio(self, chunk: bytes):
        """Envoie un chunk audio brut (PCM 16 bits, mono, 16kHz par convention)."""

    @abstractmethod
    async def transcripts(self):
        """Async iterator de TranscriptEvent."""
        yield  # pragma: no cover - declaration d'interface

    @abstractmethod
    async def close(self):
        """Ferme la connexion / libere les ressources."""
