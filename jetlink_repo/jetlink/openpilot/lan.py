"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of jetlink and is licensed under the MIT License.
See the LICENSE file in the root directory for more details.

What a large model on a dialed link (a phone over a LAN cable or Wi-Fi) gets
once it is built: its own hold, where settings.HOLD_FILE gives one, and a line
in the log saying whether its frames go ahead of camerad's publish. And, with
FALLBACK_FILE, how it is built once those before it kept falling behind: as
over Wi-Fi.
"""
from __future__ import annotations

from pathlib import Path

from jetlink.openpilot import settings

# present: once unpipelined large models on a dialed link have fallen behind by
# their held frames FALLBACK_AFTER times, every later one in this modeld is
# built as upstream builds one over Wi-Fi: pipelined, model_state.WIFI, no early
# warp. A link gone slow would otherwise have it fall behind again, join after
# join. Read as one falls behind; without the file it is not counted
FALLBACK_FILE = Path('/data/jetlink_behind_pipeline')
# not the first: a single held frame in the proof after a join is one, and the
# early warp (~14 ms a frame) and a plan a frame fresher are worth another try
FALLBACK_AFTER = 2
# how many times so far; never cleared but by reset()
_behind = 0


def fell_behind(big, dialed: bool, log) -> None:
  """The large model `big` hands back for its held frames (`big.behind`). On
  the frame loop: a stat and a line, up to FALLBACK_AFTER times."""
  global _behind
  if not dialed or fallen_back() or getattr(big, 'pipeline', False):
    return
  try:
    if not FALLBACK_FILE.exists():
      return
  except OSError:
    return
  _behind += 1
  if fallen_back():
    log.warning("jetlink: large model %s, pipelined with no early warp for the rest of this drive", big.behind)
  else:
    log.warning("jetlink: large model %s, fell behind %d of the %d times that put the rest of this drive on pipelining with no early warp",
                big.behind, _behind, FALLBACK_AFTER)


def fallen_back() -> bool:
  return _behind >= FALLBACK_AFTER


def reset() -> None:
  """As a modeld that has just started: for tests."""
  global _behind
  _behind = 0


def built(state, cameras, client, log) -> None:
  """`state` was just built on a dialed link, over the `cameras` the join
  prepared. On a driving frame: light, and nothing here may fail the build."""
  # pipelined, a frame waits by model_state.PIPELINE_HOLD, which stays
  ms = None if getattr(state, 'pipeline', False) else settings.hold_ms(log)
  if ms is not None and ms != settings.HOLD_MS_RANGE[1]:
    state.hold_frame = ms / 1e3
    log.warning("jetlink: a frame's own reply is waited for %d ms into the frame (%s)", ms, settings.HOLD_FILE)
  try:
    if state.ahead is not None:
      why = None
    else:
      why = 'pipelined after falling behind' if fallen_back() else no_early_warp(cameras, client)
  except Exception as error:
    why = f'unknown ({type(error).__name__}: {error})'
  if why is None:
    log.warning("jetlink: early warp on for this join")
  else:
    log.warning("jetlink: early warp off for this join: %s", why)


def no_early_warp(cameras, client) -> str:
  """Which of joining._ahead's conditions did not hold, asked in its order."""
  from jetlink.openpilot import ahead
  if cameras is None:
    return 'no cameras were prepared when modeld started'
  if not getattr(client, 'frame_parts', False):
    return 'the server takes no frames in parts (frame_parts)'
  t = getattr(client, 't', None)
  if not getattr(t, 'frames_ahead', False):
    on_lan = getattr(t, 'on_the_lan_cable', lambda: False)()
    return ('the link takes no frames ahead (frames_ahead): ' +
            ('on the LAN cable, but the phone offered no datagrams or their socket failed' if on_lan else
             'not on the LAN cable, or its switch file is gone'))
  if (why := ahead._distrusted.get((cameras.main.width, cameras.main.height))) is not None:
    return f'off for the rest of this drive: {why}'
  return 'it could not be made, see the warning before this'
