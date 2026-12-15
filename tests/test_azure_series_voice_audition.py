from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

from scripts import audition_azure_series_voices as audition


class FakeResponse:
    status_code = 200
    content = b"fake-mp3-audio"
    headers = {"Content-Type": "audio/mpeg"}


class FakeSession:
    def __init__(self):
        self.calls = []

    def post(self, url, *, data, headers, timeout):
        self.calls.append((url, data, headers, timeout))
        return FakeResponse()


def test_build_ssml_escapes_text_and_uses_supported_expression():
    ssml = audition.build_ssml(
        "¿Mara & Teo <recuerdan> esto?",
        voice="es-MX-DaliaNeural",
        style="cheerful",
        rate="-4%",
        pitch="+0Hz",
        volume="+0%",
    )

    root = ET.fromstring(ssml)
    assert root.attrib["{http://www.w3.org/XML/1998/namespace}lang"] == "es-MX"
    assert "&amp;" in ssml
    assert "&lt;recuerdan&gt;" in ssml
    assert 'style="cheerful"' in ssml


def test_build_ssml_rejects_unsupported_style_and_voice():
    with pytest.raises(audition.AzureAuditionError, match="no está admitido"):
        audition.build_ssml("Hola.", voice="es-MX-BeatrizNeural", style="cheerful")
    with pytest.raises(audition.AzureAuditionError, match="no admitida"):
        audition.build_ssml("Hola.", voice="es-ES-ElviraNeural")


def test_synthesize_sends_ssml_and_writes_audio(tmp_path):
    session = FakeSession()
    destination = tmp_path / "sample.mp3"

    count = audition.synthesize(
        "Hola, mundo.",
        destination,
        voice="es-MX-JorgeNeural",
        region="westeurope",
        subscription_key="not-a-real-key",
        rate="+3%",
        pitch="+2Hz",
        volume="+0%",
        style="chat",
        session=session,
    )

    assert count == len("Hola, mundo.")
    assert destination.read_bytes() == FakeResponse.content
    assert len(session.calls) == 1
    url, data, headers, timeout = session.calls[0]
    assert url == "https://westeurope.tts.speech.microsoft.com/cognitiveservices/v1"
    assert b'es-MX-JorgeNeural' in data
    assert b'style="chat"' in data
    assert headers["X-Microsoft-OutputFormat"] == audition.OUTPUT_FORMAT
    assert timeout == audition.REQUEST_TIMEOUT_SECONDS


def test_create_auditions_makes_eight_distinct_character_samples(tmp_path):
    session = FakeSession()
    output = tmp_path / "azure-audition"

    report = audition.create_auditions(
        output,
        subscription_key="not-a-real-key",
        region="westeurope",
        session=session,
    )

    assert len(report["samples"]) == 8
    assert len(session.calls) == 8
    assert len({row["voice_id"] for row in report["samples"]}) == 4
    assert report["characters_sent"] <= audition.MAX_AUDITION_CHARACTERS
    assert report["side_effects"]["approved_audio_modified"] is False
    assert report["side_effects"]["uploads_or_publishing"] is False
    assert len(list(output.glob("*.mp3"))) == 8
    assert (output / "audition-report.json").is_file()


def test_create_auditions_refuses_to_overwrite_existing_output(tmp_path):
    session = FakeSession()
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep.txt"
    marker.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError, match="no se sobrescribirá"):
        audition.create_auditions(
            output,
            subscription_key="not-a-real-key",
            region="westeurope",
            session=session,
        )

    assert marker.read_text(encoding="utf-8") == "keep"
    assert session.calls == []


def test_synthesize_rejects_http_errors_without_writing_audio(tmp_path):
    class ErrorResponse:
        status_code = 429
        content = b""
        headers = {}

    class ErrorSession:
        def post(self, *args, **kwargs):
            return ErrorResponse()

    destination = tmp_path / "failed.mp3"
    with pytest.raises(audition.AzureAuditionError, match="HTTP 429"):
        audition.synthesize(
            "Hola.",
            destination,
            voice="es-MX-DaliaNeural",
            region="westeurope",
            subscription_key="not-a-real-key",
            rate="+0%",
            pitch="+0Hz",
            volume="+0%",
            style=None,
            session=ErrorSession(),
        )
    assert not destination.exists()
