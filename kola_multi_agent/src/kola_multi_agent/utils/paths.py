from __future__ import annotations

from pathlib import Path


def project_root() -> Path:
    return Path(__file__).resolve().parents[3]


def content_dir() -> Path:
    return project_root() / "content"


def images_dir() -> Path:
    d = content_dir() / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def videos_dir() -> Path:
    d = content_dir() / "videos"
    d.mkdir(parents=True, exist_ok=True)
    return d


def captions_dir() -> Path:
    d = content_dir() / "captions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def data_dir() -> Path:
    d = project_root() / "data"
    d.mkdir(parents=True, exist_ok=True)
    return d


def music_dir() -> Path:
    d = content_dir() / "music"
    d.mkdir(parents=True, exist_ok=True)
    return d
