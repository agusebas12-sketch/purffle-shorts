from __future__ import annotations

from types import SimpleNamespace

import pytest

from purffle_shorts.cloud_video import CloudVideoError
from purffle_shorts.kling_video import KlingVideoClient, plan_episode_clip_durations
from purffle_shorts.lipsync import SyncLabsClient


class FakeResponse:
    def __init__(self, payload, status=200):
        self.payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(response=SimpleNamespace(status_code=self.status_code))

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, payload):
        self.payloads = list(payload) if isinstance(payload, list) else [payload]
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        payload = self.payloads.pop(0) if len(self.payloads) > 1 else self.payloads[0]
        return FakeResponse(payload)


def test_episode_duration_is_split_into_kling_supported_clips():
    assert plan_episode_clip_durations(45) == [30, 15]
    assert plan_episode_clip_durations(60) == [30, 30]
    with pytest.raises(CloudVideoError, match="exactamente 45 o 60"):
        plan_episode_clip_durations(40)


def test_kling_requires_approval_and_quote_before_network():
    session = FakeSession({})
    client = KlingVideoClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="aprobación"):
        client.submit_omni_clip(prompt="scene", duration_seconds=10)
    with pytest.raises(CloudVideoError, match="cotización"):
        client.submit_omni_clip(prompt="scene", duration_seconds=10, approve_this_call=True)
    assert session.calls == []


def test_kling_rejects_clip_over_30_seconds_before_network():
    session = FakeSession({})
    client = KlingVideoClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="3 a 30"):
        client.submit_omni_clip(prompt="scene", duration_seconds=45, approve_this_call=True,
                                estimated_cost_usd=1, max_cost_usd=1)
    assert session.calls == []


def test_kling_submits_portrait_omni_and_polls_same_task():
    session = FakeSession([
        {"code": 0, "data": {"task_id": "task-1", "status": "submitted"}},
        {"code": 0, "data": [{"id": "task-1", "status": "processing"}]},
    ])
    client = KlingVideoClient(api_key="secret", session=session)
    result = client.submit_omni_clip(prompt="natural acting", duration_seconds=30, approve_this_call=True,
                                     estimated_cost_usd="1.25", max_cost_usd="1.25",
                                     references=[{"type": "voice", "voice_id": "voice-1", "id": "mara"}])
    assert result["task_id"] == "task-1"
    method, url, kwargs = session.calls[0]
    assert method == "POST" and url.endswith("/omni-video/kling-4.0")
    assert kwargs["headers"]["Authorization"] == "Bearer secret"
    assert kwargs["json"]["settings"]["aspect_ratio"] == "9:16"
    assert kwargs["json"]["contents"][1]["voice_id"] == "voice-1"
    assert client.get_task("task-1")["status"] == "processing"


def test_sync_labs_requires_approval_and_price_quote_before_network():
    session = FakeSession({})
    client = SyncLabsClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="aprobación"):
        client.submit_lipsync(video_url="https://example.com/v.mp4", audio_url="https://example.com/a.wav",
                              duration_seconds=10, idempotency_key="stable")
    with pytest.raises(CloudVideoError, match="cotización"):
        client.submit_lipsync(video_url="https://example.com/v.mp4", audio_url="https://example.com/a.wav",
                              duration_seconds=10, approve_this_call=True, idempotency_key="stable")
    assert session.calls == []


def test_sync_labs_free_trial_caps_duration_and_zero_cost():
    session = FakeSession({"id": "gen-1", "status": "PENDING"})
    client = SyncLabsClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="15 segundos"):
        client.submit_lipsync(video_url="https://example.com/v.mp4", audio_url="https://example.com/a.wav",
                              duration_seconds=45, approve_this_call=True, free_trial=True,
                              idempotency_key="stable")
    assert session.calls == []
    result = client.submit_lipsync(video_url="https://example.com/v.mp4", audio_url="https://example.com/a.wav",
                                  duration_seconds=15, approve_this_call=True, free_trial=True,
                                  idempotency_key="stable")
    assert result["generation_id"] == "gen-1"
    assert session.calls[0][2]["headers"]["Idempotency-Key"] == "stable"


def test_sync_labs_supports_per_character_segments_and_preserves_fullmix():
    session = FakeSession({"id": "gen-segments", "status": "PENDING"})
    client = SyncLabsClient(api_key="test-key", session=session)
    result = client.submit_lipsync(
        video_url="https://example.com/episode.mp4", duration_seconds=20,
        approve_this_call=True, estimated_cost_usd=0.5, max_cost_usd=0.5,
        idempotency_key="segments-1", full_audio_url="https://example.com/qwen3-fullmix.wav",
        speaker_segments=[
            {"speaker_id": "mara", "start_time": 1.0, "end_time": 3.2,
             "audio_url": "https://example.com/mara.wav",
             "face_point": {"frame_number": 25, "coordinates": [360, 420]}},
            {"speaker_id": "teo", "start_time": 4.0, "end_time": 6.0,
             "audio_url": "https://example.com/teo.wav"},
        ],
    )
    assert result["generation_id"] == "gen-segments"
    body = session.calls[0][2]["json"]
    assert body["outputAudio"] == {"refId": "fullmix"}
    assert body["segments"][0]["audioInput"]["refId"] == "dialogue_001"
    assert body["segments"][0]["optionsOverride"]["active_speaker_detection"]["coordinates"] == [360, 420]
    assert body["segments"][1]["optionsOverride"]["active_speaker_detection"] == {"auto_detect": True}


def test_sync_labs_rejects_overlapping_or_out_of_range_speaker_segments():
    session = FakeSession({})
    client = SyncLabsClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="cronológicos"):
        client.submit_lipsync(
            video_url="https://example.com/episode.mp4", duration_seconds=20,
            approve_this_call=True, estimated_cost_usd=0.5, max_cost_usd=0.5,
            idempotency_key="segments-2", full_audio_url="https://example.com/qwen3-fullmix.wav",
            speaker_segments=[
                {"speaker_id": "mara", "start_time": 1.0, "end_time": 4.0,
                 "audio_url": "https://example.com/mara.wav"},
                {"speaker_id": "teo", "start_time": 3.0, "end_time": 5.0,
                 "audio_url": "https://example.com/teo.wav"},
            ],
        )
    assert session.calls == []


def test_sync_labs_get_generation_reads_existing_id():
    session = FakeSession({"id": "gen-1", "status": "COMPLETED", "outputUrl": "https://example.com/out.mp4"})
    client = SyncLabsClient(api_key="test-key", session=session)
    result = client.get_generation("gen-1")
    assert result["status"] == "COMPLETED"
    assert result["output_url"] == "https://example.com/out.mp4"


def test_paid_sync_labs_quote_cannot_exceed_user_cap():
    session = FakeSession({})
    client = SyncLabsClient(api_key="test-key", session=session)
    with pytest.raises(CloudVideoError, match="supera"):
        client.submit_lipsync(video_url="https://example.com/v.mp4", audio_url="https://example.com/a.wav",
                              duration_seconds=20, approve_this_call=True, estimated_cost_usd=2,
                              max_cost_usd=1, idempotency_key="stable")
    assert session.calls == []
