"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of jetlink and is licensed under the MIT License.
See the LICENSE file in the root directory for more details.

modeld's wait for a camera frame (sunnypilot/modeld_v2/yielding_vipc.py). Here
and not beside it: the conftests over there import openpilot. Loaded by its
path, over a fake client and a clock that only moves when something sleeps.
"""
import importlib.util
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[2] / 'sunnypilot' / 'modeld_v2' / 'yielding_vipc.py'
if not SOURCE.exists():
  pytest.skip('no qmpilot checkout around this one', allow_module_level=True)
spec = importlib.util.spec_from_file_location('yielding_vipc', SOURCE)
yv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(yv)


class Rig:
  """A camera publishing at `frames` (s), and what recv() did about it."""

  def __init__(self, frames, late=0.0):
    self.t, self.frames, self.late = 0.0, list(frames), late
    self.sleeps, self.looks = [], []

  width = 1344

  def recv(self, timeout_ms=100):
    self.looks.append((self.t, timeout_ms))
    return self.frames.pop(0) if self.frames and self.frames[0] <= self.t + 1e-9 else None

  def clock(self):
    return self.t

  def sleep(self, s):
    self.sleeps.append(s)
    self.t += s + (self.late if s > yv.POLL else 0.0)

  def clear(self):
    self.sleeps, self.looks = [], []


@pytest.fixture
def make(tmp_path, monkeypatch):
  def _make(frames, on=True, **kw):
    switch = tmp_path / 'jetlink_frame_sleep'
    if on:
      switch.touch()
    monkeypatch.setattr(yv, 'FRAME_SLEEP_FILE', str(switch))
    rig = Rig(frames, **kw)
    return rig, yv.YieldingVipc(rig, clock=rig.clock, sleep=rig.sleep)
  return _make


def seen(rig, vipc, work=0.010):
  """One frame waited for, then modeld's own work on it."""
  assert vipc.recv() is not None
  rig.t += work
  rig.clear()


def test_a_frame_already_there_is_returned_without_a_sleep(make):
  rig, vipc = make([0.010, 0.060])
  seen(rig, vipc, work=0.055)
  assert vipc.recv() == 0.060
  assert rig.sleeps == [] and len(rig.looks) == 1
  assert vipc.width == 1344   # everything else is the client's


def test_one_long_sleep_then_a_few_looks(make):
  rig, vipc = make([0.010, 0.060])
  seen(rig, vipc)
  assert vipc.recv() == 0.060
  assert rig.sleeps[0] > 0.030 and set(rig.sleeps[1:]) == {yv.POLL}
  assert len(rig.sleeps) <= 9
  assert rig.t - 0.060 <= yv.POLL + 1e-9
  assert all(timeout == 0 for _, timeout in rig.looks)


def test_every_frame_of_a_steady_camera_is_met_on_time(make):
  frames = [0.010 + 0.050 * i for i in range(200)]
  rig, vipc = make(frames)
  seen(rig, vipc)
  for due in frames[1:200]:
    assert vipc.recv() == due
    assert rig.t - due <= yv.POLL + 1e-9
    rig.t += 0.009


def test_no_sleep_past_the_timeout(make):
  rig, vipc = make([0.010, 0.060])
  seen(rig, vipc)
  started = rig.t
  assert vipc.recv(timeout_ms=10) is None
  assert rig.t == pytest.approx(started + 0.010)
  # and the prediction stands for the next call
  rig.clear()
  assert vipc.recv() == 0.060
  assert rig.t - 0.060 <= yv.POLL + 1e-9


def test_a_late_or_dropped_frame_is_polled_for(make):
  rig, vipc = make([0.010, 0.075, 0.125])
  seen(rig, vipc)
  assert vipc.recv() == 0.075
  assert sum(s > yv.POLL for s in rig.sleeps) == 1 and rig.t - 0.075 <= yv.POLL + 1e-9
  # already past the time it was due: polled from the start
  rig, vipc = make([0.010, 0.110])
  seen(rig, vipc, work=0.055)
  assert vipc.recv() == 0.110
  assert set(rig.sleeps) == {yv.POLL}


def test_a_frame_that_waited_says_nothing_of_when_the_next_is_due(make):
  # modeld came 9 ms late for the second: a sleep counted from then would be 6 ms late for the third
  rig, vipc = make([0.010, 0.060, 0.110])
  seen(rig, vipc, work=0.059)
  assert vipc.recv() == 0.060
  rig.t += 0.010
  assert vipc.recv() == 0.110
  assert rig.t - 0.110 <= yv.POLL + 1e-9
  assert set(rig.sleeps) == {yv.POLL}


def test_a_sleep_that_ends_late_does_not_add_up(make):
  frames = [0.010 + 0.050 * i for i in range(50)]
  rig, vipc = make(frames, late=0.005)
  seen(rig, vipc)
  for due in frames[1:]:
    assert vipc.recv() == due
    assert rig.t - due <= 0.0025
    rig.t += 0.009


def test_the_first_frame_and_one_after_a_timeout_are_polled_for(make):
  rig, vipc = make([0.120])
  assert vipc.recv() is None
  assert vipc.recv() == 0.120
  assert set(rig.sleeps) == {yv.POLL}


class Before:
  """The class as modeld.py had it."""

  def __init__(self, client, clock, sleep):
    self._client, self._clock, self._sleep = client, clock, sleep

  def recv(self, timeout_ms=100):
    end = self._clock() + timeout_ms / 1e3
    while True:
      buf = self._client.recv(0)
      if buf is not None or self._clock() >= end:
        return buf
      self._sleep(0.0005)


def test_without_the_switch_it_is_the_polling_it_was(make):
  frames = [0.010, 0.060, 0.113, 0.160, 0.310]
  rig, vipc = make(frames, on=False)
  old = Rig(frames)
  before = Before(old, old.clock, old.sleep)
  for timeout, work in ((100, 0.010), (100, 0.055), (10, 0.0), (100, 0.01), (100, 0.0), (100, 0.0), (100, 0.0)):
    assert vipc.recv(timeout) == before.recv(timeout)
    rig.t += work
    old.t += work
  assert rig.looks == old.looks and rig.sleeps == old.sleeps
