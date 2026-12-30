"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.

modeld's wait for a camera frame, in steps that let its other threads run.
The standard library only, so it can be tested off the device.
"""
import os
import time

# present: sleep until just before the frame is due rather than poll all the way.
# Read once, as modeld starts
FRAME_SLEEP_FILE = '/data/jetlink_frame_sleep'
# between two looks for a frame (s)
POLL = 0.0005
# the cameras are hardware-timed at 20 Hz
PERIOD = 0.05
# how long before the frame is due the sleep ends: an idle core takes up to ~1 ms to wake
GUARD = 0.003


class YieldingVipc:
  """A VisionIpcClient whose recv lets other threads run while it waits (see modeld's main)."""

  def __init__(self, client, clock=time.monotonic, sleep=time.sleep):
    self._client = client
    self._clock = clock
    self._sleep = sleep
    self._frame_sleep = os.path.exists(FRAME_SLEEP_FILE)
    # The last look that came back empty before the last frame did: no later than
    # that frame's arrival, so what is predicted from it is never late. None when
    # the frame was there already, which says nothing of when it came
    self._arrived: float | None = None

  def __getattr__(self, name):
    return getattr(self._client, name)

  def recv(self, timeout_ms=100):
    end = self._clock() + timeout_ms / 1e3
    empty_at = None
    while True:
      buf = self._client.recv(0)
      if buf is not None:
        self._arrived = empty_at
        return buf
      now = self._clock()
      if now >= end:
        return None
      wait = POLL
      if self._frame_sleep and empty_at is None and self._arrived is not None:
        # once a call; a frame already due (late or dropped) is polled for
        wait = max(POLL, min(self._arrived + PERIOD - GUARD, end) - now)
      empty_at = now
      self._sleep(wait)
