import asyncio

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.error import Error

from mina.audio import CHANNELS, SAMPLE_RATE, SAMPLE_WIDTH
from mina.voice import VoiceAdapterError


class WyomingSpeechRecognition:
    def __init__(
        self,
        host: str,
        port: int,
        *,
        connect_timeout: float = 5,
        read_timeout: float = 30,
    ) -> None:
        if not host.strip():
            raise ValueError("host must not be empty")
        if not 1 <= port <= 65535:
            raise ValueError("port must be between 1 and 65535")
        if connect_timeout <= 0 or read_timeout <= 0:
            raise ValueError("Wyoming timeouts must be positive")

        self._host = host
        self._port = port
        self._connect_timeout = connect_timeout
        self._read_timeout = read_timeout

    def transcribe(self, audio: bytes, *, language: str) -> str:
        if not audio:
            raise VoiceAdapterError("Cannot transcribe an empty utterance")

        try:
            return asyncio.run(self._transcribe(audio, language))
        except (OSError, asyncio.TimeoutError) as error:
            raise VoiceAdapterError(
                f"Unable to reach Wyoming speech recognition at "
                f"{self._host}:{self._port}"
            ) from error

    async def _transcribe(self, audio: bytes, language: str) -> str:
        async with AsyncTcpClient(
            self._host,
            self._port,
            connect_timeout=self._connect_timeout,
            read_timeout=self._read_timeout,
        ) as client:
            await client.write_event(Transcribe(language=language).event())
            await client.write_event(
                AudioStart(
                    rate=SAMPLE_RATE,
                    width=SAMPLE_WIDTH,
                    channels=CHANNELS,
                ).event()
            )
            await client.write_event(
                AudioChunk(
                    rate=SAMPLE_RATE,
                    width=SAMPLE_WIDTH,
                    channels=CHANNELS,
                    audio=audio,
                ).event()
            )
            await client.write_event(AudioStop().event())

            while True:
                event = await client.read_event()
                if event is None:
                    raise VoiceAdapterError(
                        "Wyoming closed the connection before returning a transcript"
                    )

                if Error.is_type(event.type):
                    error = Error.from_event(event)
                    raise VoiceAdapterError(
                        f"Wyoming speech recognition failed: {error.text}"
                    )

                if Transcript.is_type(event.type):
                    transcript = Transcript.from_event(event).text
                    if not transcript.strip():
                        raise VoiceAdapterError(
                            "Wyoming speech recognition returned an empty transcript"
                        )
                    return transcript
