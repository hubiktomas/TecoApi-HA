(* Universal per-room underfloor heating controller for equitherm heat pumps
   and proportional stepper valves (e.g. C-HC-0201F-E, 0..100%).

   Features:
   - Hysteresis + smooth proportional control on room air temperature
   - Optional floor minimum comfort temperature (e.g. bathroom tiles)
   - EN 1264 floor maximum protection with smooth 1.0 C throttle band
   - Automatic frost protection (< 7.0 C) even when room HVAC is OFF
   - Sensor-fault fail-safe when roomTempValid is FALSE
   - Actuator wear & variable-speed pump stability protection (deadband + rate limit) *)

FUNCTION_BLOCK fb_HARoomHeating
  VAR_INPUT
    roomTemp          : real;          (* measured room air temperature [C] *)
    floorTemp         : real;          (* measured floor probe temperature [C] *)
    setTemp           : real := 22.0;  (* target room temperature [C] from wall unit / HA *)
    hvacEnabled       : bool := true;  (* room thermostat ON/OFF from wall unit / HA *)
    heatingSeason     : bool := true;  (* global winter/summer enable from fb_HAHeatingManager *)
    roomTempValid     : bool := true;  (* sensor validity flag *)
    floorTempValid    : bool := false; (* external floor probe validity flag *)

    hysteresis        : real := 0.3;   (* air temp hysteresis deadband [C], e.g. +-0.15 C *)
    propBand          : real := 1.5;   (* proportional band [C] for smooth ramp to maxOpen *)
    minFloorTemp      : real := 0.0;   (* optional min floor temp [C]; 0.0 = disabled *)
    maxFloorTemp      : real := 29.0;  (* max floor safety limit [C] (e.g. 27 vinyl / 29-33 tile) *)
    minOpen           : real := 0.0;   (* minimum valve opening when idle [%] *)
    maxOpen           : real := 100.0; (* hydraulic balancing upper cap [%] *)
    minActiveOpen     : real := 15.0;  (* minimum opening when calling for heat [%] *)
    fallbackPosition  : real := 40.0;  (* safe opening [%] if roomTempValid is FALSE *)
    frostTemp         : real := 7.0;   (* frost protection threshold [C] *)
    deadbandStep      : real := 5.0;   (* min % change before moving actuator (keeps dT pump stable) *)
    minUpdateInterval : time := T#3m;  (* min interval between small actuator moves *)
  END_VAR
  VAR_OUTPUT
    reqPosition       : real; (* requested valve opening [0..maxOpen] -> fb_HAHeatingManager *)
    heatingActive     : bool; (* TRUE when zone actively calls for heat -> CRC0003R.heatingActive *)
    floorOverTemp     : bool; (* TRUE when floor reached maxFloorTemp -> blocks bypass dumping *)
    tempDeficit       : real; (* setTemp - roomTemp [C], positive = colder than target *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    _airDemand     : bool := false;
    _floorMinDem   : bool := false;
    _floorOverTemp : bool := false;
    _frostActive   : bool := false;
    _lastReqPos    : real := 0.0;
    _initialized   : bool := false;
    _holdTimer     : TON;
  END_VAR
  VAR_TEMP
    _halfHyst      : real;
    _airPos        : real;
    _floorMinPos   : real;
    _rawPos        : real;
    _floorScale    : real;
    _effPropBand   : real;
    _effMinActive  : real;
    _urgentChange  : bool;
  END_VAR

  _halfHyst := MAX(hysteresis * 0.5, 0.05);
  _effPropBand := MAX(propBand, 0.5);
  _effMinActive := MIN(minActiveOpen, maxOpen);

  (* 1. Frost protection (always active if room sensor is valid) *)
  IF roomTempValid THEN
    tempDeficit := setTemp - roomTemp;
    IF roomTemp <= frostTemp THEN
      _frostActive := true;
    ELSIF roomTemp >= (frostTemp + 1.0) THEN
      _frostActive := false;
    END_IF;
  ELSE
    tempDeficit := 0.0;
    _frostActive := false;
  END_IF;

  (* 2. Floor maximum safety protection (EN 1264) with 0.3 C latch hysteresis *)
  _floorScale := 1.0;
  IF floorTempValid AND (maxFloorTemp > 10.0) THEN
    IF floorTemp >= maxFloorTemp THEN
      _floorOverTemp := true;
    ELSIF floorTemp <= (maxFloorTemp - 0.3) THEN
      _floorOverTemp := false;
    END_IF;

    IF _floorOverTemp THEN
      _floorScale := 0.0;
    ELSIF floorTemp > (maxFloorTemp - 1.0) THEN
      (* Smoothly throttle down over the final 1.0 C below maxFloorTemp *)
      _floorScale := MAX(MIN(maxFloorTemp - floorTemp, 1.0), 0.0);
    END_IF;
  ELSE
    _floorOverTemp := false;
  END_IF;
  floorOverTemp := _floorOverTemp;

  (* 3. Compute raw target valve opening *)
  IF _frostActive THEN
    _rawPos := maxOpen;
    _airDemand := true;
    _floorMinDem := false;
  ELSIF (NOT heatingSeason) OR (NOT hvacEnabled) THEN
    _rawPos := 0.0;
    _airDemand := false;
    _floorMinDem := false;
  ELSIF NOT roomTempValid THEN
    (* Sensor fault fail-safe: hold safe fallback opening *)
    _rawPos := MAX(MIN(fallbackPosition, maxOpen), 0.0);
    _airDemand := (_rawPos > 0.0);
    _floorMinDem := false;
  ELSE
    (* 3a. Room air temperature hysteresis + proportional ramp *)
    IF (NOT _airDemand) AND (tempDeficit >= _halfHyst) THEN
      _airDemand := true;
    ELSIF _airDemand AND (tempDeficit <= -_halfHyst) THEN
      _airDemand := false;
    END_IF;

    IF _airDemand THEN
      _airPos := ((tempDeficit + _halfHyst) / _effPropBand) * maxOpen;
      _airPos := MAX(MIN(_airPos, maxOpen), MAX(minOpen, _effMinActive));
    ELSE
      _airPos := MAX(MIN(minOpen, maxOpen), 0.0);
    END_IF;

    (* 3b. Optional floor minimum comfort temperature *)
    _floorMinPos := 0.0;
    IF floorTempValid AND (minFloorTemp > 10.0) THEN
      IF (NOT _floorMinDem) AND (floorTemp <= (minFloorTemp - 0.3)) THEN
        _floorMinDem := true;
      ELSIF _floorMinDem AND (floorTemp >= (minFloorTemp + 0.3)) THEN
        _floorMinDem := false;
      END_IF;

      IF _floorMinDem THEN
        _floorMinPos := ((minFloorTemp + 0.3 - floorTemp) / 1.5) * maxOpen;
        _floorMinPos := MAX(MIN(_floorMinPos, maxOpen), _effMinActive);
      END_IF;
    ELSE
      _floorMinDem := false;
    END_IF;

    _rawPos := MAX(_airPos, _floorMinPos);
  END_IF;

  (* 4. Apply floor max-temperature safety throttle *)
  _rawPos := MAX(MIN(_rawPos * _floorScale, maxOpen), 0.0);

  (* 5. Anti-hunting rate limiter & deadband to protect actuators & pump *)
  _holdTimer(IN := _initialized, PT := minUpdateInterval);

  _urgentChange := (NOT _initialized)
    OR floorOverTemp
    OR _frostActive
    OR ((_rawPos = 0.0) AND (_lastReqPos > 0.0))
    OR ((_rawPos > 0.0) AND (_lastReqPos = 0.0));

  IF _urgentChange OR (_holdTimer.Q AND (ABS(_rawPos - _lastReqPos) >= deadbandStep)) THEN
    _lastReqPos := _rawPos;
    _initialized := true;
    _holdTimer(IN := false, PT := minUpdateInterval);
  END_IF;

  reqPosition := _lastReqPos;
  heatingActive := (_airDemand OR _floorMinDem OR _frostActive) AND (NOT floorOverTemp) AND (_lastReqPos > 0.5);

END_FUNCTION_BLOCK
