"""Tests for ArtistAgent style mapping from planner payload."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from kola_multi_agent.agents.artist_agent import ArtistAgent
from kola_multi_agent.core.models import Task, TaskType


def test_artist_uses_bright_style_from_payload(monkeypatch):
    captured: dict[str, str] = {}

    def fake_generate_batch(self, prompt, count, style):
        captured["style"] = style
        return True, ["fake1.jpg"]

    monkeypatch.setattr(ArtistAgent, "_generate_batch", fake_generate_batch)

    agent = ArtistAgent()
    task = Task(TaskType.CREATE_IMAGE, {"prompt": "x", "count": 1, "style_tags": ["Bright"]})

    result = agent.run(task, {})

    assert result.success is True
    assert captured["style"] == "Bright"


def test_artist_uses_nsfw_style_from_payload(monkeypatch):
    captured: dict[str, str] = {}

    def fake_generate_batch(self, prompt, count, style):
        captured["style"] = style
        return True, ["fake1.jpg"]

    monkeypatch.setattr(ArtistAgent, "_generate_batch", fake_generate_batch)

    agent = ArtistAgent()
    task = Task(TaskType.CREATE_IMAGE, {"prompt": "x", "count": 1, "style_tags": ["NSFW"]})

    result = agent.run(task, {})

    assert result.success is True
    assert captured["style"] == "NSFW"


def test_artist_uses_default_style_when_missing(monkeypatch):
    captured: dict[str, str] = {}

    def fake_generate_batch(self, prompt, count, style):
        captured["style"] = style
        return True, ["fake1.jpg"]

    monkeypatch.setattr(ArtistAgent, "_generate_batch", fake_generate_batch)

    agent = ArtistAgent()
    task = Task(TaskType.CREATE_IMAGE, {"prompt": "x", "count": 1})

    result = agent.run(task, {})

    assert result.success is True
    assert captured["style"] == "Anime"
