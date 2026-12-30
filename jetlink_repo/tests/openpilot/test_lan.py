"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of jetlink and is licensed under the MIT License.
See the LICENSE file in the root directory for more details.

A large model on a dialed link: its own hold (settings.HOLD_FILE), and the
line saying whether its frames go ahead, at the first join and the ones after.
"""
from __future__ import annotations

import sys
import time
from types import SimpleNamespace
from unittest import mock

import numpy as np
import pytest

from jetlink.openpilot import ahead, joining, lan, link, model_state, settings, warp
from tests.openpilot import fakes
from tests.openpilot.test_ahead import BUFFERS, TIMING, Rig
from tests.openpilot.test_model_state import STATEFUL, FakeClient, FakeWarp, ModelStateTest, spec_for


@pytest.fixture
def hold_file(tmp_path, monkeypatch):
  path = tmp_path / 'jetlink_hold_ms'
  monkeypatch.setattr(settings, 'HOLD_FILE', path)
  return path


# -- the hold --------------------------------------------------------------------

@pytest.mark.parametrize('text, ms', [(None, None), ('', 36), ('\n', 36), ('20', 20), ('40\n', 40), ('46', 46)])
def test_the_file_says_the_hold(hold_file, text, ms):
  log = fakes.RecordingLog()
  if text is not None:
    hold_file.write_text(text)
  assert settings.hold_ms(log) == ms
  assert log.lines() == []


@pytest.mark.parametrize('content', [b'19', b'47', b'-36', b'0', b'36.5', b'fast', b'36 ms', b'\xff\xfe'])
def test_anything_else_is_the_default_and_said_once(hold_file, content):
  log = fakes.RecordingLog()
  hold_file.write_bytes(content)
  assert settings.hold_ms(log) is None
  assert len(log.lines('warning')) == 1


def test_a_file_that_cannot_be_read_is_the_default(hold_file):
  log = fakes.RecordingLog()
  hold_file.mkdir()
  assert settings.hold_ms(log) is None
  assert len(log.lines('warning')) == 1


class TimedClient(FakeClient):
  """Replies that come `reply_at` s into the frame, on a clock of the test's
  that infer_end moves: a reply past the hold is a held frame."""

  def __init__(self, clock):
    super().__init__()
    self.clock, self.began = clock, 0.0
    self.reply_at = 0.0

  def infer_begin(self, *args, **kwargs):
    self.began = self.clock.t
    return super().infer_begin(*args, **kwargs)

  def infer_end(self, seq, hold=None):
    back = self.began + self.reply_at - self.clock.t
    self.late = {seq} if hold is not None and back > hold else set()
    self.clock.t += back if hold is None else min(back, hold)
    return super().infer_end(seq, hold)


def timed_state(monkeypatch, pipeline=False):
  clock = SimpleNamespace(t=100.0)
  monkeypatch.setattr(model_state.time, 'perf_counter', lambda: clock.t)
  client, spec = TimedClient(clock), spec_for(STATEFUL)
  log = fakes.RecordingLog()
  state = model_state.JetlinkModelState(client, spec, FakeWarp(np.zeros(np.prod(spec.warped_shape), np.uint8)), face=fakes.FACE,
                                        log=log, event=lambda name, **fields: None, pipeline=pipeline)
  return state, client, log


@pytest.mark.parametrize('text, reply_ms, held', [(None, 40, False), (None, 47, True), ('', 35, False), ('', 37, True),
                                                  ('30', 29, False), ('30', 31, True), ('99', 40, False)])
def test_a_reply_past_the_hold_is_a_held_frame(hold_file, monkeypatch, text, reply_ms, held):
  if text is not None:
    hold_file.write_text(text)
  state, client, log = timed_state(monkeypatch)
  lan.built(state, None, client, log)
  ModelStateTest.frames(state, 1)   # an output to hold
  client.reply_at = reply_ms / 1e3
  ModelStateTest.frames(state, 1)
  assert state.held is held
  assert log.has('reply is waited for') is (text in ('', '30'))


def test_a_shadow_frame_with_nothing_to_hold_waits_by_the_same_hold(hold_file, monkeypatch):
  hold_file.touch()
  state, client, log = timed_state(monkeypatch)
  lan.built(state, None, client, log)
  client.reply_at = 0.040
  end = state.end
  monkeypatch.setattr(state, 'end', lambda after_enqueue=None: end(after_enqueue, unused=True))
  assert ModelStateTest.frames(state, 1) == [None]
  assert client.holds == [pytest.approx(0.036)]


def test_a_pipelined_model_keeps_its_own(hold_file, monkeypatch):
  hold_file.touch()
  state, client, log = timed_state(monkeypatch, pipeline=True)
  lan.built(state, None, client, log)
  assert state.hold_frame is None and not log.has('reply is waited for')


# -- the line on the early warp ----------------------------------------------------

def dialed(rig, **t):
  """Rig's client as the join sees one on the LAN cable."""
  rig.client.frame_parts = True
  rig.client.t = SimpleNamespace(**{'frames_ahead': True, 'on_the_lan_cable': lambda: True, **t})
  return rig.client


def build(rig, client, log, cameras='rig'):
  """What joining.build does for the early warp: made, and the line."""
  cameras = rig.cameras if cameras == 'rig' else cameras
  state = SimpleNamespace(ahead=joining._ahead(cameras, client, rig.warp, (8, 8), log))
  lan.built(state, cameras, client, log)
  return state.ahead


@pytest.fixture
def rig(monkeypatch, hold_file):
  r = Rig(monkeypatch)
  monkeypatch.setattr(ahead, '_measured', {(r.cameras.main.width, r.cameras.main.height): TIMING})
  yield r
  r.close()


def test_a_second_build_after_a_leave_warps_early_too(rig):
  # what outlives a leave (the cameras, the warp, the measured timing) is good
  # for the next join: nothing was polled for 3 s, then a new AheadWarp
  log = fakes.RecordingLog()
  rig.learn()
  rig.publish(BUFFERS)
  assert rig.ahead.take(rig.bufs(BUFFERS), rig.transforms, BUFFERS + 1) is not None
  rig.ahead.stop()    # the demote's, on the frame loop
  rig.close()         # the join thread's
  first = rig.ahead
  rig.ahead = build(rig, dialed(rig), log)
  assert rig.ahead is not None and rig.ahead is not first
  n = BUFFERS + 60
  early = [rig.frame(n + i) for i in range(5)]
  assert early[0] is None and all(e is not None for e in early[1:])
  assert log.lines() == ['jetlink: early warp on for this join']


@pytest.mark.parametrize('why', ['no cameras', 'frame_parts', 'on the LAN cable, but', 'not on the LAN cable', 'rest of this drive: RowsChanged',
                                 'could not be made'])
def test_an_early_warp_that_is_off_says_why_in_a_line(rig, monkeypatch, why):
  log, client, cameras = fakes.RecordingLog(), dialed(rig), rig.cameras
  if why == 'no cameras':
    cameras = None
  elif why == 'frame_parts':
    client.frame_parts = False
  elif 'LAN cable' in why:
    client = dialed(rig, frames_ahead=False, on_the_lan_cable=lambda: 'but' in why)
  elif 'RowsChanged' in why:
    ahead._distrusted[(cameras.main.width, cameras.main.height)] = 'RowsChanged: frame 9'
  else:
    monkeypatch.setattr(ahead, 'AheadWarp', mock.Mock(side_effect=RuntimeError('no')))
  assert build(rig, client, log, cameras) is None
  lines = [line for line in log.lines() if 'early warp off for this join' in line]
  assert len(lines) == 1 and why in lines[0]


def test_the_line_never_fails_a_build(rig):
  log, client = fakes.RecordingLog(), dialed(rig, frames_ahead=False, on_the_lan_cable=mock.Mock(side_effect=RuntimeError('gone')))
  assert build(rig, client, log) is None
  assert log.has('off for this join: unknown (RuntimeError: gone)')


class JoinTest(fakes.OpenpilotTest):
  """join()'s own build: on a dialed link and nowhere else."""

  def test_only_a_dialed_link_gets_either(self):
    self.patch(joining, 'SMALL_WARMUP_FRAMES', 0)
    p = mock.patch.dict(sys.modules, fakes.fake_tinygrad())
    p.start()
    self.addCleanup(p.stop)
    self.patch(link, 'present_early')
    self.patch(warp, 'Warp')
    self.patch(self.parts.warps, 'load')
    self.patch(settings, 'HOLD_FILE', self.tmp / 'jetlink_hold_ms').touch()
    self.patch(settings, 'STRICT_FILE', self.tmp / 'jetlink_strict').touch()
    client = mock.Mock(dead=False)
    self.patch(link, 'open_link', return_value=(client, SimpleNamespace(model_hw=(128, 256))))
    self.op.engaged = False
    for mode, hold in (('wifi', 0.036), ('usb', None)):
      with self.subTest(mode):
        self.op.set_mode(mode)
        big = mock.Mock(pipeline=False, hold_frame=None, behind=None)
        self.patch(joining, 'JetlinkModelState', return_value=big)
        self.op.log.records.clear()
        s = joining.join(self.parts, 1928, 1208, fakes.SHAPES[0]()[0])
        self.addCleanup(lambda s=s: (s.close(), s._thread.join(5)))
        end = time.monotonic() + 5
        while s._joined is None and time.monotonic() < end:
          time.sleep(0.001)
        s.run({}, {}, {})
        self.assertIs(s._big, big)
        self.assertEqual(big.hold_frame, hold)
        said = [line for line in self.op.log.lines() if 'early warp' in line]
        self.assertEqual(len(said), 1 if mode == 'wifi' else 0)
