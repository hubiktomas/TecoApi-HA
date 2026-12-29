(* PIR motion sensor wrapper over fb_iSensorPIR with HA sub-second debounce control.
   - Note: per Tecomat fb_iSensorPIR (TXV 003 59), `in` is active-low (0 = motion, NC contact),
     while `out` is active-high (TRUE = motion detected).
   - HA entities unlocked: motion binary_sensor + Trigger debounce config number [s]. *)

FUNCTION_BLOCK fb_HASensorPir
  VAR_INPUT
    in    : bool;              (* PIR contact input: 0 = motion detected (NC alarm contact) *)
    delay : time := T#0s;      (* trigger debounce duration; supports sub-second e.g. T#0.5s *)
    name  : string [48];       (* display name shown in HA *)
    area  : string [32] := ''; (* optional HA room / suggested_area *)
    icon  : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out   : bool;              (* TRUE when motion is detected *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName     {PUBLIC_API} : string [48];            (* [R] display name *)
    apiType     {PUBLIC_API} : string [16] := 'sensor'; (* [R] HA platform type *)
    apiClass    {PUBLIC_API} : string [16] := 'motion'; (* [R] HA BinarySensorDeviceClass *)
    apiArea     {PUBLIC_API} : string [32];            (* [R] HA suggested_area *)
    apiIcon     {PUBLIC_API} : string [32];            (* [R] custom MDI icon *)

    apiOut      {PUBLIC_API} : bool;                   (* [R] live motion state *)
    apiDelaySec {PUBLIC_API} : real;                   (* [R/W Shadow-Copy] trigger debounce [s], 0..3600 *)

    internalPir      : fb_iSensorPIR;
    _prevApiDelaySec : real;
    _bootSynced      : bool := false;
  END_VAR
  VAR RETAIN
    _delaySec         : real := 0.0;
    _prevInDelaySec   : real := 0.0;
    _hasRetainedDelay : bool := false;
  END_VAR
  VAR_TEMP
    _inDelaySec : real;
  END_VAR

  _inDelaySec := UDINT_TO_REAL(TIME_TO_UDINT(delay)) / 1000.0;

  IF NOT _hasRetainedDelay THEN
    _delaySec := MAX(MIN(_inDelaySec, 3600.0), 0.0);
    _prevInDelaySec := _inDelaySec;
    _hasRetainedDelay := true;
  END_IF;

  IF NOT _bootSynced THEN
    _delaySec := MAX(MIN(_delaySec, 3600.0), 0.0);
    apiDelaySec := _delaySec;
    _prevApiDelaySec := _delaySec;
    _bootSynced := true;
  END_IF;

  IF ABS(apiDelaySec - _prevApiDelaySec) > 0.01 THEN
    _delaySec := MAX(MIN(apiDelaySec, 3600.0), 0.0);
  ELSIF ABS(_inDelaySec - _prevInDelaySec) > 0.01 THEN
    _delaySec := MAX(MIN(_inDelaySec, 3600.0), 0.0);
    _prevInDelaySec := _inDelaySec;
  END_IF;

  internalPir.in := in;
  internalPir.delay := UDINT_TO_TIME(REAL_TO_UDINT(_delaySec * 1000.0));
  internalPir.name := name;

  internalPir();

  out := internalPir.out;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiOut := out;

  apiDelaySec := _delaySec;
  _prevApiDelaySec := _delaySec;

END_FUNCTION_BLOCK
