"""Character dialogue audio production for Purffle series.

New production dialogue uses only the locally installed Qwen3-TTS Base ICL engine.
Legacy Edge/Chatterbox manifests remain readable for inspection but cannot be rendered.
No media is uploaded or published.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any


class AudioProductionError(ValueError):
    """Invalid audio manifest or unavailable synthesis/rendering dependency."""


_CHATTERBOX_MODEL = None
_CHATTERBOX_DEVICE = None


def _load_chatterbox():
    """Load the optional multilingual V3 model once per process."""
    global _CHATTERBOX_MODEL, _CHATTERBOX_DEVICE
    if _CHATTERBOX_MODEL is not None:
        return _CHATTERBOX_MODEL
    try:
        import torch
        from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    except ImportError as exc:
        raise AudioProductionError(
            "El motor Chatterbox no está instalado. Instala el extra opcional "
            "'purffle-shorts[chatterbox]' en un entorno compatible."
        ) from exc
    if torch.cuda.is_available():
        device = "cuda"
    elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        device = "mps"
    else:
        device = "cpu"
    try:
        _CHATTERBOX_MODEL = ChatterboxMultilingualTTS.from_pretrained(
            device=device, t3_model="v3",
        )
    except Exception as exc:
        raise AudioProductionError(f"No se pudo cargar Chatterbox Multilingual V3: {exc}") from exc
    _CHATTERBOX_DEVICE = device
    return _CHATTERBOX_MODEL


def _synthesize_chatterbox(
    text: str, destination: Path, *, reference_audio: Path,
    exaggeration: float = 0.5, cfg_weight: float = 0.5,
) -> None:
    """Generate Spanish dialogue using a consented character reference recording."""
    if not reference_audio.is_file():
        raise AudioProductionError(f"No existe el audio de referencia vocal: {reference_audio}")
    try:
        import torchaudio
        model = _load_chatterbox()
        waveform = model.generate(
            text,
            language_id="es",
            audio_prompt_path=str(reference_audio),
            exaggeration=exaggeration,
            cfg_weight=cfg_weight,
        )
        wav_path = destination.with_suffix(".wav")
        torchaudio.save(str(wav_path), waveform.detach().cpu(), model.sr)
        binary = shutil.which("ffmpeg")
        if not binary:
            raise AudioProductionError("FFmpeg es necesario para convertir la voz Chatterbox a MP3.")
        result = subprocess.run(
            [binary, "-y", "-loglevel", "error", "-i", str(wav_path),
             "-codec:a", "libmp3lame", "-b:a", "192k", str(destination)],
            capture_output=True, text=True, check=False,
        )
        wav_path.unlink(missing_ok=True)
        if result.returncode:
            raise AudioProductionError("No se pudo convertir el audio Chatterbox: " + result.stderr[-800:])
    except AudioProductionError:
        raise
    except Exception as exc:
        raise AudioProductionError(f"Falló la síntesis Chatterbox: {exc}") from exc


def _synthesize_qwen3_tts(
    text: str, destination: Path, *, reference_audio: Path,
    reference_text: str, seed: int,
) -> None:
    """Synthesize Spanish dialogue with the locally installed Qwen3-TTS Base ICL engine."""
    binary = os.environ.get("PURFFLE_QWEN3_TTS_BIN") or shutil.which("qwen-tts")
    model = os.environ.get("PURFFLE_QWEN3_TTS_MODEL")
    codec = os.environ.get("PURFFLE_QWEN3_TTS_CODEC")
    missing = [name for name, value in (
        ("PURFFLE_QWEN3_TTS_BIN (o qwen-tts en PATH)", binary),
        ("PURFFLE_QWEN3_TTS_MODEL", model),
        ("PURFFLE_QWEN3_TTS_CODEC", codec),
    ) if not value]
    if missing:
        raise AudioProductionError("Falta configurar Qwen3-TTS local: " + ", ".join(missing) + ".")
    if not Path(binary).is_file() or not os.access(binary, os.X_OK):
        raise AudioProductionError(f"El ejecutable Qwen3-TTS no existe o no es ejecutable: {binary}")
    for label, value in (("modelo Base", model), ("codec/tokenizer", codec)):
        if not Path(value).is_file():
            raise AudioProductionError(f"No existe el {label} Qwen3-TTS: {value}")
    if not reference_audio.is_file():
        raise AudioProductionError(f"No existe la referencia sintética aprobada: {reference_audio}")
    try:
        with wave.open(str(reference_audio), "rb") as wav:
            valid_wav = (
                wav.getnchannels() == 1 and wav.getframerate() == 24000
                and wav.getsampwidth() == 2 and wav.getnframes() > 0
            )
    except (OSError, wave.Error) as exc:
        raise AudioProductionError(f"La referencia Qwen3 no es un WAV PCM válido: {exc}") from exc
    if not valid_wav:
        raise AudioProductionError("La referencia Qwen3 debe ser WAV PCM mono, 24 kHz y 16-bit.")
    if not isinstance(reference_text, str) or not reference_text.strip():
        raise AudioProductionError("Qwen3 necesita el texto exacto de la referencia vocal.")
    wav_path = destination.with_suffix(".qwen3.wav")
    reference_text_path = destination.with_suffix(".qwen3-ref.txt")
    reference_text_path.write_text(reference_text.strip(), encoding="utf-8")
    command = [
        str(binary), "--model", str(model), "--codec", str(codec),
        "--ref-wav", str(reference_audio), "--ref-text", str(reference_text_path),
        "--lang", "Spanish", "--seed", str(seed), "-o", str(wav_path),
    ]
    try:
        result = subprocess.run(
            command, input=text, capture_output=True, text=True, check=False, timeout=900,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioProductionError("Qwen3-TTS superó el límite local de 15 minutos para una línea.") from exc
    except OSError as exc:
        raise AudioProductionError(f"No se pudo iniciar Qwen3-TTS: {exc}") from exc
    finally:
        reference_text_path.unlink(missing_ok=True)
    if result.returncode or not wav_path.is_file() or wav_path.stat().st_size == 0:
        detail = (result.stderr or result.stdout or "sin diagnóstico del motor")[-1200:]
        raise AudioProductionError(f"Qwen3-TTS no generó el WAV: {detail}")
    try:
        with wave.open(str(wav_path), "rb") as wav:
            if (wav.getnframes() <= 0 or wav.getnchannels() != 1
                    or wav.getframerate() != 24000 or wav.getsampwidth() != 2):
                raise AudioProductionError("Qwen3-TTS debe producir WAV PCM mono, 24 kHz y 16-bit.")
    except (OSError, wave.Error) as exc:
        raise AudioProductionError(f"Qwen3-TTS generó un WAV ilegible: {exc}") from exc
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise AudioProductionError("FFmpeg es necesario para convertir el WAV Qwen3-TTS a MP3.")
    converted = subprocess.run(
        [ffmpeg_bin, "-y", "-loglevel", "error", "-i", str(wav_path),
         "-codec:a", "libmp3lame", "-b:a", "192k", str(destination)],
        capture_output=True, text=True, check=False, timeout=180,
    )
    if converted.returncode or not destination.is_file() or destination.stat().st_size == 0:
        raise AudioProductionError("No se pudo convertir el audio Qwen3-TTS: " + converted.stderr[-1000:])
    wav_path.unlink(missing_ok=True)


def _safe_asset(root: Path, value: str, label: str, required: bool = True) -> Path | None:
    if not value and not required:
        return None
    candidate = (root / value).resolve()
    if candidate != root.resolve() and root.resolve() not in candidate.parents:
        raise AudioProductionError(f"La ruta de {label} escapa de la carpeta del manifiesto.")
    if not candidate.is_file():
        raise AudioProductionError(f"No existe el archivo de {label}: {candidate}")
    return candidate


def validate_audio_manifest(data: dict[str, Any], root: Path) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise AudioProductionError("Se requiere audio-manifest schema_version=1.")
    characters = data.get("characters")
    scenes = data.get("scenes")
    if not isinstance(characters, dict) or not characters:
        raise AudioProductionError("Define characters como mapa character_id → voice.")
    if not isinstance(scenes, list) or not scenes:
        raise AudioProductionError("El manifiesto necesita escenas.")
    for character_id, voice in characters.items():
        if not isinstance(character_id, str) or not character_id.strip():
            raise AudioProductionError("ID de personaje no válido.")
        if not isinstance(voice, str) or not voice.strip() or len(voice) > 100:
            raise AudioProductionError(f"Voz no válida para {character_id}.")
    voice_ids = list(characters.values())
    if len(set(voice_ids)) != len(voice_ids):
        raise AudioProductionError("Cada personaje debe tener una identidad de voz distinta; no se permite compartir la misma voz asignada.")
    voice_profiles = data.get("voice_profiles", {})
    voice_configs = data.get("voice_configs", {})
    if not isinstance(voice_configs, dict):
        raise AudioProductionError("voice_configs debe ser un mapa por personaje.")
    clean_configs = {}
    for character_id, config in voice_configs.items():
        if character_id not in characters or not isinstance(config, dict):
            raise AudioProductionError(f"Configuración de motor no válida: {character_id}.")
        engine = config.get("engine", "edge_tts")
        if engine not in {"edge_tts", "chatterbox", "qwen3_tts_cpp"}:
            raise AudioProductionError(f"Motor de voz no compatible para {character_id}: {engine}.")
        clean = dict(config)
        if engine in {"chatterbox", "qwen3_tts_cpp"}:
            reference_root = root.resolve()
            declared_root = data.get("voice_reference_root")
            if declared_root:
                reference_root = Path(str(declared_root)).expanduser().resolve()
                if reference_root not in (root.resolve(), *root.resolve().parents):
                    raise AudioProductionError("voice_reference_root debe ser la raíz de la serie o una carpeta superior autorizada.")
            reference = _safe_asset(reference_root, str(config.get("reference_audio", "")),
                                     f"audio de referencia de {character_id}")
            clean["reference_audio"] = reference
            if engine == "qwen3_tts_cpp":
                reference_text = config.get("reference_text")
                seed = config.get("seed")
                if not isinstance(reference_text, str) or not reference_text.strip() or len(reference_text) > 1000:
                    raise AudioProductionError(f"reference_text no válido para {character_id}.")
                if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 2147483647:
                    raise AudioProductionError(f"seed debe ser un entero no negativo para {character_id}.")
                clean["reference_text"] = reference_text.strip()
                clean["seed"] = seed
            if engine == "chatterbox":
                model_name = config.get("model", "multilingual-v3")
                if model_name != "multilingual-v3":
                    raise AudioProductionError(f"Modelo Chatterbox no compatible: {model_name}.")
                for key, default in (("exaggeration", 0.5), ("cfg_weight", 0.5)):
                    value = config.get(key, default)
                    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 1:
                        raise AudioProductionError(f"{key} debe estar entre 0 y 1 para {character_id}.")
                    clean[key] = float(value)
        clean_configs[character_id] = clean
    qwen_references = [
        str(config["reference_audio"].resolve())
        for config in clean_configs.values()
        if config.get("engine") == "qwen3_tts_cpp"
    ]
    if len(set(qwen_references)) != len(qwen_references):
        raise AudioProductionError("Cada personaje necesita una referencia vocal Qwen3 propia; no se permite reutilizar la misma referencia para dos voces.")
    if not isinstance(voice_profiles, dict):
        raise AudioProductionError("voice_profiles debe ser un mapa de perfiles por personaje.")
    clean_profiles = {}
    for character_id, profile in voice_profiles.items():
        if character_id not in characters or not isinstance(profile, dict):
            raise AudioProductionError(f"Perfil de voz no válido: {character_id}.")
        rate = profile.get("rate", "+0%")
        pitch = profile.get("pitch", "+0Hz")
        volume = profile.get("volume", "+0%")
        if (not isinstance(rate, str) or len(rate) > 12 or rate[-1:] != "%"
                or not isinstance(pitch, str) or len(pitch) > 12 or not pitch.endswith("Hz")
                or not isinstance(volume, str) or len(volume) > 12 or volume[-1:] != "%"):
            raise AudioProductionError(f"Prosodia no válida para {character_id}.")
        clean_profiles[character_id] = {"rate": rate, "pitch": pitch, "volume": volume}
    prepared = []
    total = 0.0
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            raise AudioProductionError(f"Escena {index} no válida.")
        duration = scene.get("duration")
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.5 <= duration <= 900:
            raise AudioProductionError(f"Duración no válida en escena {index}.")
        total += float(duration)
        if total > 900:
            raise AudioProductionError("El audio total supera 15 minutos.")
        dialogue = scene.get("dialogue", [])
        if not isinstance(dialogue, list):
            raise AudioProductionError("dialogue debe ser una lista.")
        clean = []
        for line in dialogue:
            if not isinstance(line, dict):
                raise AudioProductionError("Línea de diálogo no válida.")
            character_id, text = line.get("character_id"), line.get("text")
            if character_id not in characters:
                raise AudioProductionError(f"Personaje sin voz asignada: {character_id}")
            if not isinstance(text, str) or not text.strip() or len(text) > 5000:
                raise AudioProductionError("Texto de diálogo vacío o demasiado largo.")
            clean.append({"character_id": character_id, "text": text.strip()})
        prepared.append({"duration": float(duration), "dialogue": clean})
    music = _safe_asset(root, str(data.get("music", "")), "música", required=False)
    music_volume = data.get("music_volume", 0.16)
    if (isinstance(music_volume, bool) or not isinstance(music_volume, (int, float))
            or not 0 <= music_volume <= 1):
        raise AudioProductionError("music_volume debe ser un número entre 0 y 1.")
    music_ducking = data.get("music_ducking", True)
    if not isinstance(music_ducking, bool):
        raise AudioProductionError("music_ducking debe ser true o false.")
    effects = []
    for effect in data.get("effects", []):
        if not isinstance(effect, dict):
            raise AudioProductionError("Efecto de sonido no válido.")
        path = _safe_asset(root, str(effect.get("file", "")), "efecto")
        at = effect.get("at", 0)
        volume = effect.get("volume", 0.7)
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not 0 <= at <= total:
            raise AudioProductionError("Instante de efecto fuera de la duración.")
        if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not 0 <= volume <= 2:
            raise AudioProductionError("Volumen de efecto fuera de rango.")
        effects.append({"file": path, "at": float(at), "volume": float(volume)})
    return [{"duration": total, "scenes": prepared, "music": music, "music_volume": float(music_volume),
              "music_ducking": music_ducking, "effects": effects,
              "voice_profiles": clean_profiles, "voice_configs": clean_configs}]


async def _synthesize_edge(
    text: str, voice: str, destination: Path, *, rate: str = "+0%",
    pitch: str = "+0Hz", volume: str = "+0%",
) -> None:
    try:
        import edge_tts
    except ImportError as exc:
        raise AudioProductionError("Instala edge-tts para generar voces gratuitas.") from exc
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume=volume).save(str(destination))


def _required_scene_duration(
    scene_duration: float,
    clip_durations: list[float],
    *,
    minimum_pause: float = 0.35,
    boundary_pause: float = 0.35,
) -> float:
    """Return the authored duration or the minimum safe duration for full dialogue."""
    if scene_duration <= 0 or minimum_pause < 0 or boundary_pause < 0:
        raise AudioProductionError("Parámetros de duración de escena no válidos.")
    if any(duration <= 0 for duration in clip_durations):
        raise AudioProductionError("Duración de diálogo no válida.")
    required = (
        sum(clip_durations)
        + minimum_pause * max(0, len(clip_durations) - 1)
        + (boundary_pause if clip_durations else 0.0)
    )
    return max(float(scene_duration), required)


def _schedule_scene_offsets(
    scene_duration: float, clip_durations: list[float], *, minimum_pause: float = 0.35,
) -> list[float]:
    """Place complete speech clips sequentially with balanced natural pauses."""
    if not clip_durations:
        return []
    if any(duration <= 0 for duration in clip_durations):
        raise AudioProductionError("Duración de diálogo no válida.")
    pause_slots = len(clip_durations) + 1
    fixed_pauses = minimum_pause * max(0, len(clip_durations) - 1)
    remaining = scene_duration - sum(clip_durations) - fixed_pauses
    if remaining < 0:
        raise AudioProductionError(
            "Los diálogos hablados superan la duración de la escena; "
            "reduce el texto o amplía la escena."
        )
    flexible_pause = remaining / pause_slots
    starts = []
    cursor = flexible_pause
    for index, duration in enumerate(clip_durations):
        starts.append(cursor)
        cursor += duration
        if index < len(clip_durations) - 1:
            cursor += minimum_pause + flexible_pause
    return starts


def render_dialogue_audio(
    manifest_path: str | Path,
    output_path: str | Path,
    *,
    synthesize=None,
    ffmpeg: str | None = None,
    ffprobe: str | None = None,
    timing_output: str | Path | None = None,
    max_duration: float | None = None,
) -> Path:
    """Synthesize each character line and mix a timed episode soundtrack to MP3."""
    manifest_path = Path(manifest_path).expanduser().resolve()
    output_path = Path(output_path).expanduser().resolve()
    timing_path = Path(timing_output).expanduser().resolve() if timing_output is not None else None
    work = output_path.parent / (output_path.stem + "-audio-work")
    for candidate in (output_path, timing_path, work):
        if candidate is not None and candidate.exists():
            raise AudioProductionError(
                f"Producción protegida: la ruta ya existe y no se sobrescribirá: {candidate}"
            )
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AudioProductionError(f"No se pudo leer el manifiesto: {exc}") from exc
    prepared = validate_audio_manifest(data, manifest_path.parent)[0]
    if synthesize is None:
        speakers = {
            line["character_id"]
            for scene in prepared["scenes"]
            for line in scene["dialogue"]
        }
        for character_id in sorted(speakers):
            config = prepared["voice_configs"].get(character_id, {})
            if config.get("engine") != "qwen3_tts_cpp":
                raise AudioProductionError(
                    f"Producción bloqueada para {character_id}: Purffle solo utiliza "
                    "Qwen3-TTS local (engine=qwen3_tts_cpp). Los manifiestos históricos "
                    "Edge/Chatterbox se conservan para consulta y no pueden sintetizarse."
                )
    binary = ffmpeg or shutil.which("ffmpeg")
    if not binary:
        raise AudioProductionError("FFmpeg no está instalado.")
    probe_binary = ffprobe or shutil.which("ffprobe")
    if any(scene["dialogue"] for scene in prepared["scenes"]) and not probe_binary:
        raise AudioProductionError("FFprobe es necesario para medir la duración real de cada diálogo.")
    work.mkdir(parents=True, exist_ok=False)
    clips: list[tuple[Path, float]] = []
    scene_cursor = 0.0
    scene_timing: list[dict[str, float]] = []
    dialogue_timing: list[dict[str, Any]] = []
    async def create_clips():
        nonlocal scene_cursor
        clip_index = 0
        for scene_index, scene in enumerate(prepared["scenes"]):
            scene_clips: list[tuple[Path, float]] = []
            for line in scene["dialogue"]:
                clip_index += 1
                target = work / f"dialogue-{clip_index:04d}.mp3"
                character_id = line["character_id"]
                voice = data["characters"][character_id]
                voice_config = prepared["voice_configs"].get(character_id, {})
                if synthesize is None:
                    # Qwen3 is the only production synthesis engine; errors are fatal.
                    # There is deliberately no Edge TTS or Chatterbox fallback.
                    await asyncio.to_thread(
                        _synthesize_qwen3_tts, line["text"], target,
                        reference_audio=voice_config["reference_audio"],
                        reference_text=voice_config["reference_text"],
                        seed=voice_config["seed"],
                    )
                else:
                    # Explicitly injected synthesizers are a test seam, not a production fallback.
                    await synthesize(line["text"], voice, target)
                if not target.is_file() or target.stat().st_size == 0:
                    raise AudioProductionError(f"No se generó el diálogo {clip_index}.")
                probe = subprocess.run(
                    [probe_binary, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", str(target)],
                    capture_output=True, text=True, check=False,
                )
                try:
                    clip_duration = float(probe.stdout.strip())
                except (TypeError, ValueError):
                    clip_duration = 0.0
                if probe.returncode or clip_duration <= 0:
                    raise AudioProductionError(
                        f"No se pudo medir la duración del diálogo {clip_index}."
                    )
                scene_clips.append((target, clip_duration))
            clip_durations = [duration for _, duration in scene_clips]
            actual_duration = _required_scene_duration(
                scene["duration"], clip_durations,
            )
            if max_duration is not None and scene_cursor + actual_duration > max_duration:
                raise AudioProductionError(
                    f"La sincronización necesita {scene_cursor + actual_duration:.2f} s; "
                    f"el límite del episodio es {max_duration:.2f} s."
                )
            offsets = _schedule_scene_offsets(actual_duration, clip_durations)
            clips.extend(
                (path, scene_cursor + offset)
                for (path, _), offset in zip(scene_clips, offsets)
            )
            for line, (_, clip_duration), offset in zip(scene["dialogue"], scene_clips, offsets):
                dialogue_start = scene_cursor + offset
                dialogue_timing.append({
                    "scene_index": scene_index,
                    "character_id": line["character_id"],
                    "text": line["text"],
                    "start": dialogue_start,
                    "end": dialogue_start + clip_duration,
                })
            scene_timing.append({
                "scene_index": float(scene_index),
                "original_duration": float(scene["duration"]),
                "duration": float(actual_duration),
                "start": float(scene_cursor),
            })
            scene_cursor += actual_duration
    asyncio.run(create_clips())
    prepared["duration"] = scene_cursor
    # Keep global effect cues aligned when an earlier scene grows.
    for effect in prepared["effects"]:
        original_at = effect["at"]
        original_cursor = 0.0
        accumulated_extension = 0.0
        for timing in scene_timing:
            original_end = original_cursor + timing["original_duration"]
            if original_at < original_end:
                break
            accumulated_extension += timing["duration"] - timing["original_duration"]
            original_cursor = original_end
        effect["at"] = original_at + accumulated_extension
    if timing_path is not None:
        timing_path.parent.mkdir(parents=True, exist_ok=True)
        timing_path.write_text(
            json.dumps({
                "duration": scene_cursor,
                "scenes": scene_timing,
                "dialogue": dialogue_timing,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    if not clips and prepared["music"] is None and not prepared["effects"]:
        raise AudioProductionError("No hay diálogos, música ni efectos para mezclar.")
    inputs: list[str] = []
    for path, _ in clips:
        inputs += ["-i", str(path)]
    music_index = None
    if prepared["music"]:
        if not probe_binary:
            raise AudioProductionError("FFprobe es necesario para medir la duración de la música.")
        music_index = len(clips)
        # Use a finite demuxer loop count. An infinite -stream_loop can keep
        # the input alive after atrim has produced the requested audio window,
        # preventing filters such as sidechaincompress from receiving EOF.
        music_probe = subprocess.run(
            [probe_binary or shutil.which("ffprobe"), "-v", "error",
             "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(prepared["music"])],
            capture_output=True, text=True, check=False, timeout=15,
        )
        try:
            music_duration = float(music_probe.stdout.strip())
        except (TypeError, ValueError):
            music_duration = 0.0
        if music_probe.returncode or music_duration <= 0:
            raise AudioProductionError("No se pudo medir la duración de la música.")
        music_repeats = max(0, int((prepared["duration"] - 1e-9) // music_duration))
        if music_repeats > 10000:
            raise AudioProductionError("La música requeriría un número excesivo de repeticiones.")
        if music_repeats:
            inputs += ["-stream_loop", str(music_repeats)]
        inputs += ["-i", str(prepared["music"])]
    effect_indices = []
    for effect in prepared["effects"]:
        effect_indices.append(len(clips) + (1 if music_index is not None else 0) + len(effect_indices))
        inputs += ["-i", str(effect["file"])]

    filters = []
    voice_labels = []
    for index, (_, start) in enumerate(clips):
        delay = round(start * 1000)
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume=1.0[v{index}]")
        voice_labels.append(f"[v{index}]")

    final_labels = []
    if voice_labels:
        filters.append(
            "".join(voice_labels)
            + f"amix=inputs={len(voice_labels)}:duration=longest:dropout_transition=0[voicebus]"
        )
        final_labels.append("[voicebus]")

    if music_index is not None:
        filters.append(
            f"[{music_index}:a]volume={prepared['music_volume']},"
            f"atrim=0:{prepared['duration']},asetpts=PTS-STARTPTS[music]"
        )
        if voice_labels and prepared["music_ducking"]:
            # Avoid sidechaincompress framesync: attenuate the score only
            # during measured dialogue intervals. This is deterministic,
            # keeps the music timeline intact, and works across FFmpeg builds.
            intervals = [
                f"between(t\\,{line['start']:.6f}\\,{line['end']:.6f})"
                for line in dialogue_timing
            ]
            if intervals:
                enable = "+".join(intervals)
                filters.append(
                    f"[music]volume=0.25:enable='{enable}'[ducked]"
                )
                final_labels.append("[ducked]")
            else:
                final_labels.append("[music]")
        else:
            final_labels.append("[music]")

    for index, effect in zip(effect_indices, prepared["effects"]):
        delay = round(effect["at"] * 1000)
        filters.append(f"[{index}:a]adelay={delay}|{delay},volume={effect['volume']}[fx{index}]")
        final_labels.append(f"[fx{index}]")

    if not final_labels:
        raise AudioProductionError("No hay pistas de audio utilizables.")
    # Do not feed a single already-mixed bus through amix a second time.
    # amix is a multi-input framesync filter; a one-input instance is redundant
    # and has caused FFmpeg builds to stall on short offline dialogue renders.
    if len(final_labels) == 1:
        final_input = final_labels[0]
    else:
        filters.append(
            "".join(final_labels)
            + f"amix=inputs={len(final_labels)}:duration=longest:dropout_transition=2[finalbus]"
        )
        final_input = "[finalbus]"
    filters.append(
        f"{final_input}apad,atrim=0:{prepared['duration']},"
        "loudnorm=I=-16:TP=-1.5:LRA=11[out]"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Bound both the encoded duration and the process lifetime. In particular,
    # looping music inputs must never keep an offline render alive indefinitely.
    render_timeout = max(30.0, min(180.0, prepared["duration"] * 4 + 30))
    command = [
        binary, "-y", "-loglevel", "error",
        # Serialize this small graph: FFmpeg's default filter-graph worker pool
        # can stall on multi-input framesync graphs on constrained CI runners.
        "-filter_complex_threads", "1", *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "192k",
        "-t", f"{prepared['duration']:.6f}", str(output_path),
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, check=False,
            timeout=render_timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise AudioProductionError(
            f"FFmpeg excedió el límite de {render_timeout:.0f} segundos al mezclar el audio."
        ) from exc
    if result.returncode or not output_path.is_file() or output_path.stat().st_size == 0:
        raise AudioProductionError("FFmpeg no pudo mezclar el audio: " + result.stderr[-1000:])
    return output_path
