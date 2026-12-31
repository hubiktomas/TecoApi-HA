(* Proportional heating valve controller (0..100%) with Shadow-Copy RETAIN last-writer-wins.
   - Accepts both PLC heating-controller updates (slow-ramp safe) and HA manual overrides.
   - HA entities unlocked: valve + Actuator running binary_sensor + Target position sensor. *)

FUNCTION_BLOCK fb_HAValve
  VAR_INPUT
    setPosition       : real := 50.0;     (* target opening [0..100%] from heating controller *)
    currentPositionIn : real;             (* actual valve position feedback [0..100%], e.g. VSTAT.POSITION *)
    runIn             : bool;             (* actuator motor running feedback, e.g. VSTAT.RUN *)
    name              : string [48];      (* display name shown in HA *)
    area              : string [32] := ''; (* optional HA room / suggested_area (for standalone use) *)
    icon              : string [32] := ''; (* optional HA MDI icon, e.g. 'mdi:valve' *)
  END_VAR
  VAR_OUTPUT
    out               : real;         (* commanded valve opening [0..100%]; wire to VCONT.POSITION *)
    currentPosition   : real;         (* pass-through of currentPositionIn [0..100%] *)
    run               : bool;         (* pass-through of runIn *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName            {PUBLIC_API} : string [48];             (* [R] display name *)
    apiType            {PUBLIC_API} : string [16] := 'valve';   (* [R] HA platform type *)
    apiClass           {PUBLIC_API} : string [16] := 'heating'; (* [R] proportional heating valve class *)
    apiArea            {PUBLIC_API} : string [32];             (* [R] optional HA room / suggested_area *)
    apiIcon            {PUBLIC_API} : string [32];             (* [R] optional custom MDI icon *)

    apiSetPosition     {PUBLIC_API} : real; (* [R/W Shadow-Copy] bidirectional target [0..100%] *)
    apiCurrentPosition {PUBLIC_API} : real; (* [R] actual actuator position [0..100%] *)
    apiOut             {PUBLIC_API} : real; (* [R] active commanded output [0..100%] *)
    apiRun             {PUBLIC_API} : bool; (* [R] diagnostic actuator running flag *)

    _prevApiSetPos     : real;
    _bootSynced        : bool := false; (* resets to FALSE on every PLC restart *)
  END_VAR
  VAR RETAIN
    _targetPosition    : real := 50.0;
    _prevPlcSetPos     : real := 50.0; (* RETAIN so editing defaults in PLC is detected across restarts *)
    _hasRetainedPos    : bool := false; (* FALSE only on initial cold start *)
  END_VAR
  VAR_TEMP
  END_VAR

  (* 1. Cold start only: seed retained target from heating controller output *)
  IF NOT _hasRetainedPos THEN
    _targetPosition := MAX(MIN(setPosition, 100.0), 0.0);
    _prevPlcSetPos := setPosition;
    _hasRetainedPos := true;
  END_IF;

  (* 2. Every PLC restart (warm or cold): sync non-retain API & shadow copy *)
  IF NOT _bootSynced THEN
    _targetPosition := MAX(MIN(_targetPosition, 100.0), 0.0);
    apiSetPosition := _targetPosition;
    _prevApiSetPos := _targetPosition;
    _bootSynced := true;
  END_IF;

  (* 3. Last-writer-wins: follow HA API writes or heating controller changes
        Only advance _prevPlcSetPos when a change is accepted so slow ramps are never missed! *)
  IF ABS(apiSetPosition - _prevApiSetPos) > 0.1 THEN
    _targetPosition := MAX(MIN(apiSetPosition, 100.0), 0.0);
  ELSIF ABS(setPosition - _prevPlcSetPos) > 0.1 THEN
    _targetPosition := MAX(MIN(setPosition, 100.0), 0.0);
    _prevPlcSetPos := setPosition;
  END_IF;

  out := _targetPosition;
  currentPosition := currentPositionIn;
  run := runIn;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiRun := run;
  apiCurrentPosition := currentPosition;
  apiOut := out;

  (* 4. Publish clamped value & update API shadow copy *)
  apiSetPosition := _targetPosition;
  _prevApiSetPos := _targetPosition;

END_FUNCTION_BLOCK
