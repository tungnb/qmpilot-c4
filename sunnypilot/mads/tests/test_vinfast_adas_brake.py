import pytest

from cereal import log, custom
from opendbc.car import structs
from openpilot.selfdrive.selfdrived.events import Events
from openpilot.selfdrive.selfdrived.state import StateMachine as SelfdriveStateMachine
from openpilot.sunnypilot.mads import vinfast_adas_brake
from openpilot.sunnypilot.mads.helpers import MadsSteeringModeOnBrake
from openpilot.sunnypilot.mads.mads import ModularAssistiveDrivingSystem
from openpilot.sunnypilot.mads.vinfast_adas_brake import AdasBrake
from openpilot.sunnypilot.selfdrive.selfdrived.events import EventsSP

ButtonType = structs.CarState.ButtonEvent.Type
EventName = log.OnroadEvent.EventName
EventNameSP = custom.OnroadEventSP.EventName

REMAIN_ACTIVE = MadsSteeringModeOnBrake.REMAIN_ACTIVE
PAUSE = MadsSteeringModeOnBrake.PAUSE
DISENGAGE = MadsSteeringModeOnBrake.DISENGAGE


# The rule on its own

def _rule(on=True):
  return AdasBrake("vinfast", True, exists=lambda _path: on)


def test_the_rule_needs_vinfast_remain_active_and_the_switch_file():
  assert AdasBrake("vinfast", True, exists=lambda _path: True).on
  assert not AdasBrake("vinfast", True, exists=lambda _path: False).on
  assert not AdasBrake("vinfast", False, exists=lambda _path: True).on
  assert not AdasBrake("hyundai", True, exists=lambda _path: True).on


def test_the_switch_file_is_the_one_under_data():
  seen = []
  AdasBrake("vinfast", True, exists=lambda path: seen.append(path) or False)
  assert seen == ['/data/mads_adas_brake_cancels']


def test_off_it_never_cancels_and_keeps_no_state():
  rule = _rule(on=False)
  assert not rule.cancels(True, True, False)
  assert not rule.cancels(True, False, True)
  assert not rule.adas


def test_steering_only_is_not_cancelled_by_the_brake():
  rule = _rule()
  assert not rule.cancels(False, False, False)
  assert not rule.cancels(True, False, False)
  for _ in range(5):
    assert not rule.cancels(True, False, True)


def test_once_acc_was_on_the_brake_cancels_also_after_acc_dropped():
  rule = _rule()
  assert not rule.cancels(True, True, False)
  assert not rule.cancels(True, False, False)  # ACC dropped out by itself
  assert not rule.cancels(True, False, False)
  assert rule.cancels(True, False, True)


def test_steering_going_off_clears_the_mode():
  rule = _rule()
  rule.cancels(True, True, False)
  assert rule.cancels(True, False, True)
  assert not rule.cancels(False, False, True)  # steering is off now, brake still down
  assert not rule.cancels(True, False, True)   # armed again with SPD+, brake still down


def test_acc_on_with_steering_off_cancels_nothing():
  rule = _rule()
  assert not rule.cancels(False, True, True)
  assert not rule.cancels(False, False, True)
  assert not rule.adas


# Through the real MADS and the real longitudinal state machine

class _Params:
  def __init__(self, mode):
    self._mode = mode

  def get_bool(self, key, **_kwargs):
    return key in ("Mads", "MadsMainCruiseAllowed", "MadsUnifiedEngagementMode")

  def get(self, key, **_kwargs):
    return self._mode if key == "MadsSteeringMode" else 0


class _DiskParams:
  def get_bool(self, _key):
    return False


class _Selfdrive:
  def __init__(self, mode):
    self.CP = structs.CarParams(carFingerprint="VINFAST_VF9", brand="vinfast")
    self.CP.passive = False
    self.CP_SP = structs.CarParamsSP()
    self.params = _Params(mode)
    self.events = Events()
    self.events_sp = EventsSP()
    self.state_machine = SelfdriveStateMachine()
    self.initialized = True
    self.enabled = False
    self.active = False
    self.sm = {"pandaStates": []}
    self.CS_prev = structs.CarState()
    self.CS_prev.cruiseState.available = True


def _car_state(acc=False, button=None, pressed=False, brake=False):
  cs = structs.CarState()
  cs.cruiseState.available = True
  cs.cruiseState.enabled = acc
  cs.brakePressed = brake
  cs.vEgo = 10.0
  if button is not None:
    be = cs.init("buttonEvents", 1)
    be[0].type = button
    be[0].pressed = pressed
  return cs


class _Car:
  """One selfdrived step at a time, in selfdrived's own order."""

  def __init__(self, mode):
    self.sd = _Selfdrive(mode)
    self.mads = ModularAssistiveDrivingSystem(self.sd)

  def step(self, cs, *events):
    sd = self.sd
    sd.events.clear()
    sd.events_sp.clear()
    for event in events:
      sd.events.add(event)
    self.mads.suppress_vinfast_long_engage(sd.events, cs)
    sd.enabled, sd.active = sd.state_machine.update(sd.events)
    self.mads.update(cs)
    sd.CS_prev = cs

  def adas_button(self):
    self.step(_car_state(acc=True), EventName.pcmEnable)
    self.step(_car_state(acc=True))

  def spd_plus(self):
    self.step(_car_state(button=ButtonType.accelCruise, pressed=True))
    self.step(_car_state(button=ButtonType.accelCruise, pressed=False), EventName.buttonEnable)

  def spd_minus(self):
    self.step(_car_state(button=ButtonType.decelCruise, pressed=True))
    self.step(_car_state(button=ButtonType.decelCruise, pressed=False), EventName.buttonEnable)

  def brake(self, frames=5):
    # The car drops its ACC on the brake, so pcmDisable comes with pedalPressed.
    for _ in range(frames):
      self.step(_car_state(brake=True), EventName.pedalPressed, EventName.pcmDisable)

  def release_brake(self):
    self.step(_car_state(), EventName.pcmDisable)

  def acc_drops_out(self, frames=3):
    for _ in range(frames):
      self.step(_car_state(), EventName.pcmDisable)

  @property
  def long(self):
    return self.sd.enabled

  @property
  def steering(self):
    return self.mads.enabled and self.mads.active


@pytest.fixture
def car_for(monkeypatch, tmp_path):
  monkeypatch.setattr("openpilot.sunnypilot.mads.mads.Params", _DiskParams)

  def _build(mode=REMAIN_ACTIVE, switch=True):
    switch_file = tmp_path / "mads_adas_brake_cancels"
    if switch:
      switch_file.touch()
    monkeypatch.setattr(vinfast_adas_brake, "SWITCH_FILE", str(switch_file))
    return _Car(mode)

  return _build


def test_adas_button_then_brake_turns_everything_off(car_for):
  car = car_for()
  car.adas_button()
  assert car.long and car.steering

  car.brake(frames=1)
  assert car.sd.events_sp.has(EventNameSP.lkasDisable)
  assert not car.long and not car.mads.enabled

  car.brake()
  car.release_brake()
  assert not car.long and not car.mads.enabled


def test_spd_plus_then_brake_keeps_steering_and_spd_minus_turns_it_off(car_for):
  car = car_for()
  car.spd_plus()
  assert car.steering and not car.long

  car.brake()
  assert not car.sd.events_sp.has(EventNameSP.lkasDisable)
  assert car.steering
  car.release_brake()
  assert car.steering

  car.spd_minus()
  assert not car.mads.enabled and not car.long


def test_adas_button_after_spd_plus_makes_the_brake_cancel_everything(car_for):
  car = car_for()
  car.spd_plus()
  car.adas_button()
  assert car.long and car.steering

  car.brake()
  assert not car.long and not car.mads.enabled


def test_brake_still_cancels_steering_when_acc_dropped_out_first(car_for):
  car = car_for()
  car.adas_button()
  car.acc_drops_out()
  assert not car.long and car.steering

  car.brake(frames=1)
  assert not car.mads.enabled


def test_after_a_brake_cancel_spd_plus_is_steering_only_again(car_for):
  car = car_for()
  car.adas_button()
  car.brake()
  car.release_brake()
  assert not car.mads.enabled

  car.spd_plus()
  assert car.steering and not car.long
  car.brake()
  assert car.steering


def test_spd_plus_with_the_brake_still_down_after_a_cancel_stays_on(car_for):
  car = car_for()
  car.adas_button()
  car.brake()
  assert not car.mads.enabled

  car.step(_car_state(button=ButtonType.accelCruise, pressed=True, brake=True), EventName.pedalPressed, EventName.pcmDisable)
  car.step(_car_state(button=ButtonType.accelCruise, pressed=False, brake=True),
           EventName.pedalPressed, EventName.pcmDisable, EventName.buttonEnable)
  assert car.steering and not car.long
  car.brake()
  assert car.steering


def test_without_the_switch_file_remain_active_is_as_before(car_for):
  car = car_for(switch=False)
  car.adas_button()
  car.brake()
  assert not car.long
  assert car.steering


def test_disengage_mode_is_as_before(car_for):
  car = car_for(mode=DISENGAGE)
  assert not car.mads.adas_brake.on

  car.spd_plus()
  assert car.steering
  car.brake(frames=1)
  assert not car.mads.enabled

  car.release_brake()
  car.adas_button()
  assert car.long and car.steering
  car.brake(frames=1)
  assert not car.long and not car.mads.enabled


def test_pause_mode_is_as_before(car_for):
  car = car_for(mode=PAUSE)
  assert not car.mads.adas_brake.on

  car.adas_button()
  assert car.long and car.steering
  car.brake()
  assert not car.long
  assert car.mads.enabled and not car.mads.active
  car.release_brake()
  assert car.steering
