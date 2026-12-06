from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LectureOptions:
    write_transcript_json: bool
    capture_slides: bool
    model_size: str = 'base'
    language: str | None = None
    transcribe_enabled: bool = False
    output_txt: Path | None = None
    scene_threshold: float = 0.05
    output_resolution: tuple[int, int] | None = None


@dataclass(frozen=True)
class LectureResult:
    output_dir: Path
    transcript_json: Path | None
    images_json: Path | None
