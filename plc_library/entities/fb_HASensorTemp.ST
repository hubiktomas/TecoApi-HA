(* Filtered temperature sensor wrapper over fb_iSensorTemp with HA calibration offset.
   - Shadow-Copy RETAIN apiOffset (-10.0 .. +10.0 C) editable from HA.
   - HA entities unlocked: temperature sensor + Calibration offset config number. *)

FUNCTION_BLOCK fb_HASensorTemp
  VAR_INPUT
    in         : real;              (* raw temperature reading [C] *)
    offset     : real := 0.0;       (* default calibration offset [-10.0 .. +10.0 C] *)
    filterTime : time := T#30s;     (* 1st-order filter time constant; T#0s disables filtering *)
    name       : string [48];       (* display name shown in HA *)
    area       : string [32] := ''; (* optional HA room / suggested_area *)
    icon       : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out        : real;              (* filtered and offset-calibrated temperature [C] *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName   {PUBLIC_API} : string [48];                 (* [R] display name *)
    apiType   {PUBLIC_API} : string [16] := 'sensor';     (* [R] HA platform type *)
    apiClass  {PUBLIC_API} : string [16] := 'temperature'; (* [R] HA SensorDeviceClass *)
    apiArea   {PUBLIC_API} : string [32];                 (* [R] HA suggested_area *)
    apiIcon   {PUBLIC_API} : string [32];                 (* [R] custom MDI icon *)

    apiValue  {PUBLIC_API} : real;                        (* [R] calibrated temperature [C] *)
    apiUnits  {PUBLIC_API} : string [16] := 'C';          (* [R] unit; HA normalizes 'C' to degC *)
    apiOffset {PUBLIC_API} : real;                        (* [R/W Shadow-Copy] calibration offset [C] *)

    internalSensor     : fb_iSensorTemp;
    _prevApiOffset     : real;
    _bootSynced        : bool := false;
  END_VAR
  VAR RETAIN
    _offset            : real := 0.0;
    _prevInOffset      : real := 0.0;
    _hasRetainedOffset : bool := false;
  END_VAR
  VAR_TEMP
  END_VAR

  IF NOT _hasRetainedOffset THEN
    _offset := MAX(MIN(offset, 10.0), -10.0);
    _prevInOffset := offset;
    _hasRetainedOffset := true;
  END_IF;

  IF NOT _bootSynced THEN
    _offset := MAX(MIN(_offset, 10.0), -10.0);
    apiOffset := _offset;
    _prevApiOffset := _offset;
    _bootSynced := true;
  END_IF;

  IF ABS(apiOffset - _prevApiOffset) > 0.01 THEN
    _offset := MAX(MIN(apiOffset, 10.0), -10.0);
  ELSIF ABS(offset - _prevInOffset) > 0.01 THEN
    _offset := MAX(MIN(offset, 10.0), -10.0);
    _prevInOffset := offset;
  END_IF;

  internalSensor.in := in;
  internalSensor.offset := _offset;
  internalSensor.filterTime := filterTime;
  internalSensor.name := name;

  internalSensor();

  out := internalSensor.out;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiValue := out;

  apiOffset := _offset;
  _prevApiOffset := _offset;

END_FUNCTION_BLOCK
