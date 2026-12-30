"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of jetlink and is licensed under the MIT License.
See the LICENSE file in the root directory for more details.

After large models on a dialed link fall behind twice (lan.FALLBACK_FILE): how
the ones after them are built, through join() and the frames that decide it.
"""
from __future__ import annotations

import sys
import time
from types import SimpleNamespace
from unittest import mock

from jetlink.openpilot import joining, lan, link, model_state, settings, warp
from tests.openpilot import fakes
from tests.openpilot.test_joining import FakeModel

SAID = 'pipelined with no early warp for the rest of this drive'
ONCE = 'fell behind 1 of the 2 times'
OFF = 'jetlink: early warp off for this join: pipelined after falling behind'


class FallbackTest(fakes.OpenpilotTest):
  def setUp(self):
    super().setUp()
    lan.reset()
    self.addCleanup(lan.reset)
    self.patch(joining, 'SMALL_WARMUP_FRAMES', 0)
    for name in ('REJOIN_DELAY_QUICK', 'REJOIN_DELAY', 'LAG_REJOIN_DELAY_MAX'):
      self.patch(joining, name, 0.0)
    p = mock.patch.dict(sys.modules, fakes.fake_tinygrad())
    p.start()
    self.addCleanup(p.stop)
    self.patch(link, 'present_early')
    self.patch(warp, 'Warp')
    self.patch(self.parts.warps, 'load')
    self.client = mock.Mock(dead=False)
    self.patch(link, 'open_link', return_value=(self.client, SimpleNamespace(model_hw=(128, 256))))
    self.early = mock.Mock()
    self.ahead = self.patch(joining, '_ahead', return_value=self.early)
    # the comma's own files: strict there, the fallback's as each test says
    self.patch(settings, 'HOLD_FILE', self.tmp / 'jetlink_hold_ms')
    self.strict = self.patch(settings, 'STRICT_FILE', self.tmp / 'jetlink_strict')
    self.patch(settings, 'PIPELINE_OFF_FILE', self.tmp / 'jetlink_pipeline_off').touch()
    self.switch = self.patch(lan, 'FALLBACK_FILE', self.tmp / 'jetlink_behind_pipeline')
    self.strict.touch()
    self.op.engaged = False
    # every large model built, and what it was built with
    self.built = []
    self.patch(joining, 'JetlinkModelState', side_effect=self._model)

  def _model(self, client, spec, warp, *, rules, pipeline, **kwargs):
    big = FakeModel('big', chestnut=True, client=client)
    big.rules, big.pipeline, big.ahead, big.hold_frame = rules, pipeline, None, None
    big.prepare = lambda *args: None
    big.send = lambda *args: None
    big.end = lambda *args, **kw: {'from': 'big'}
    self.built.append(big)
    return big

  def join(self, mode='wifi'):
    self.op.set_mode(mode)
    s = joining.join(self.parts, 1928, 1208, fakes.SHAPES[0]()[0])
    self.addCleanup(lambda: (s.close(), s._thread.join(5)))
    self.next_build(s)
    return s

  def next_build(self, s):
    """Frames until the next large model is built."""
    count, end = len(self.built), time.monotonic() + 5
    while len(self.built) == count and time.monotonic() < end:
      s.run({}, {}, {})
      time.sleep(0.001)
    self.assertEqual(len(self.built), count + 1, 'never built again')
    return self.built[-1]

  def fall_behind(self, s, why='held 5 frames in a row'):
    self.built[-1].behind = why
    s.run({}, {}, {})

  def assert_as_before(self, big):
    self.assertEqual((big.rules, big.pipeline), (None, False))
    self.assertIs(big.ahead, self.early)

  def assert_fallen_back(self, big):
    self.assertIs(big.rules, model_state.WIFI)
    self.assertIs(big.pipeline, True)
    self.assertIsNone(big.ahead)

  def lines(self, text):
    return [line for line in self.op.log.lines('warning') if text in line]

  def test_without_the_switch_the_next_is_built_as_the_first(self):
    s = self.join()
    self.assert_as_before(self.built[0])
    for _ in range(3):
      self.fall_behind(s)
      self.assert_as_before(self.next_build(s))
    self.assertEqual(self.lines(SAID) + self.lines(ONCE) + self.lines(OFF), [])

  def test_those_without_the_switch_are_not_counted(self):
    s = self.join()
    self.fall_behind(s)
    self.next_build(s)
    self.switch.touch()
    self.fall_behind(s)
    self.assertEqual((len(self.lines(ONCE)), self.lines(SAID)), (1, []))
    self.assert_as_before(self.next_build(s))

  def test_once_is_said_and_changes_nothing(self):
    self.switch.touch()
    s = self.join()
    self.fall_behind(s)
    self.assertEqual((len(self.lines(ONCE)), self.lines(SAID)), (1, []))
    self.assert_as_before(self.next_build(s))
    self.assertEqual(self.lines(OFF), [])
    lan.reset()   # the count with it: the next is a first again
    self.fall_behind(s)
    self.assertFalse(lan.fallen_back())

  def test_twice_and_every_later_one_is_built_as_over_wifi(self):
    self.switch.touch()
    s = self.join()
    self.fall_behind(s)
    self.assert_as_before(self.next_build(s))
    self.fall_behind(s)
    self.assertEqual(self.lines(SAID), ['jetlink: large model held 5 frames in a row, ' + SAID])
    self.ahead.reset_mock()
    self.switch.unlink()   # recorded already: nothing to undo
    self.assert_fallen_back(self.next_build(s))
    self.assertEqual(self.lines(OFF), [OFF])
    # and after that one falls behind in turn, still, said no more than once
    self.fall_behind(s)
    self.assert_fallen_back(self.next_build(s))
    self.ahead.assert_not_called()
    self.assertEqual(len(self.lines(SAID)), 1)

  def test_one_that_falls_behind_in_its_proof_behind_the_small_model_counts(self):
    self.switch.touch()
    self.op.engaged = True
    self.op.set_mode('wifi')
    s = joining.join(self.parts, 1928, 1208, fakes.SHAPES[0]()[0])
    self.addCleanup(lambda: (s.close(), s._thread.join(5)))
    s.v_ego, s.steer_deg = 20.0, 0.0
    self.next_build(s)
    self.assertIsNotNone(s._shadow)
    self.fall_behind(s, 'held frame 7 of the first 20')
    self.assert_as_before(self.next_build(s))
    self.fall_behind(s, 'held frame 7 of the first 20')
    self.assertEqual(len(self.lines(SAID)), 1)
    self.assert_fallen_back(self.next_build(s))

  def test_a_pipelined_one_falling_behind_changes_nothing(self):
    self.switch.touch()
    self.strict.unlink()
    settings.PIPELINE_OFF_FILE.unlink()
    s = self.join()
    for _ in range(3):
      self.assertTrue(self.built[-1].pipeline)
      self.fall_behind(s)
      self.assertIs(self.next_build(s).ahead, self.early)
    self.assertFalse(lan.fallen_back())
    self.assertEqual(self.lines(SAID) + self.lines(ONCE), [])

  def test_a_lost_link_a_bad_output_and_dropped_frames_are_not_it(self):
    self.switch.touch()
    s = self.join()
    for error in (RuntimeError('link gone'), joining.P.NotFinite('frame 3')):
      self.built[-1].raises = error
      s.run({}, {}, {})
      self.assert_as_before(self.next_build(s))
    s.frame_drop_ratio = joining.DROP_LIMIT * 2
    s.run({}, {}, {})
    s.frame_drop_ratio = 0.0
    self.assertIsNone(s._big)
    self.assert_as_before(self.next_build(s))
    self.assertFalse(lan.fallen_back())
    self.assertEqual(self.lines(ONCE), [])

  def test_the_usb_cable_is_never_affected(self):
    self.switch.touch()
    s = self.join('usb')
    for _ in range(3):
      self.fall_behind(s)
      self.assert_as_before(self.next_build(s))
    self.assertEqual(self.lines(ONCE) + self.lines(SAID), [])
    # not even by those recorded on a dialed link
    for _ in range(lan.FALLBACK_AFTER):
      lan.fell_behind(SimpleNamespace(behind='held'), True, self.op.log)
    self.assertTrue(lan.fallen_back())
    self.fall_behind(s)
    self.assert_as_before(self.next_build(s))
    self.assertEqual(self.lines(OFF), [])
