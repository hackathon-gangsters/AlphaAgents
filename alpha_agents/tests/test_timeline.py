from alpha_agents.agent.timeline import TimelineRecorder


def test_record_and_build():
    recorder = TimelineRecorder()
    recorder.record("Step 1", "content 1")
    recorder.record("Step 2", "content 2")

    entries = recorder.build()
    assert len(entries) == 2
    assert entries[0] == {"label": "Step 1", "content": "content 1"}
    assert entries[1] == {"label": "Step 2", "content": "content 2"}


def test_build_returns_copy():
    recorder = TimelineRecorder()
    recorder.record("Step", "content")
    entries = recorder.build()
    entries.clear()
    assert len(recorder.build()) == 1


def test_build_empty():
    recorder = TimelineRecorder()
    assert recorder.build() == []
