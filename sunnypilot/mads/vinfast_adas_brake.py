"""VinFast: the button that engaged decides what the brake does to steering.

Only with the switch file, on VinFast, and with "Steering Mode on Brake Pedal"
set to Remain Active. In that mode the panda keeps steering allowed while the
brake is pressed, and the stricter half is decided here:

  ADAS button (the car's ACC came on, so openpilot drives the speed too)
    → the brake turns steering off as well, as Disengage mode does
  SPD+ alone (steering only)
    → the brake leaves steering on; SPD- turns it off

The last engage wins. Once ACC has been on, the brake cancels steering for as
long as steering stays on, also after ACC has dropped out by itself. Steering
that went off and is armed again with SPD+ starts as steering only.

Without the switch file, or in Pause or Disengage mode, nothing here runs.
"""
import os

SWITCH_FILE = '/data/mads_adas_brake_cancels'


class AdasBrake:
  def __init__(self, brand: str, remain_active: bool, exists=os.path.exists):
    self.on = brand == "vinfast" and remain_active and exists(SWITCH_FILE)
    self.adas = False  # ACC has been on since steering last came on

  def cancels(self, mads_enabled: bool, long_enabled: bool, braking: bool) -> bool:
    """Call every frame. True when this frame's brake must turn steering off."""
    if not self.on:
      return False

    if long_enabled:
      self.adas = True
    elif not mads_enabled:
      self.adas = False

    return self.adas and mads_enabled and braking
