(* Illuminance sensor wrapper over fb_iSensorLight with HA darkness threshold.
   - Output `out` is TRUE when measured illuminance `in` is BELOW `minLevel` (dark).
   - HA entities unlocked: illuminance sensor [lx] + below threshold binary_sensor + Light threshold number. *)

FUNCTION_BLOCK fb_HASensorLight
  VAR_INPUT
    in         : uint;              (* raw illuminance reading [lx] *)
    minLevel   : uint := 200;       (* default darkness threshold [lx] *)
    filterTime : time := T#30s;     (* filter time constant passed to fb_iSensorLight *)
    name       : string [48];       (* display name shown in HA *)
    area       : string [32] := ''; (* optional HA room / suggested_area *)
    icon       : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out        : bool;              (* TRUE when in < minLevel (dark / below threshold) *)
    value      : uint;              (* current illuminance reading [lx] *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName     {PUBLIC_API} : string [48];                 (* [R] display name *)
    apiType     {PUBLIC_API} : string [16] := 'sensor';     (* [R] HA platform type *)
    apiClass    {PUBLIC_API} : string [16] := 'illuminance'; (* [R] HA SensorDeviceClass *)
    apiArea     {PUBLIC_API} : string [32];                 (* [R] HA suggested_area *)
    apiIcon     {PUBLIC_API} : string [32];                 (* [R] custom MDI icon *)

    apiValue    {PUBLIC_API} : uint;                        (* [R] live illuminance [lx] *)
    apiOut      {PUBLIC_API} : bool;                        (* [R] TRUE when below threshold *)
    apiUnits    {PUBLIC_API} : string [16] := 'lx';         (* [R] engineering unit *)
    apiMinLevel {PUBLIC_API} : uint;                        (* [R/W Shadow-Copy] darkness threshold [lx] *)

    internalSensor    : fb_iSensorLight;
    _prevApiMinLevel  : uint;
    _bootSynced       : bool := false;
  END_VAR
  VAR RETAIN
    _minLevel         : uint := 200;
    _prevInMinLevel   : uint := 200;
    _hasRetainedLevel : bool := false;
  END_VAR
  VAR_TEMP
  END_VAR

  IF NOT _hasRetainedLevel THEN
    _minLevel := minLevel;
    _prevInMinLevel := minLevel;
    _hasRetainedLevel := true;
  END_IF;

  IF NOT _bootSynced THEN
    apiMinLevel := _minLevel;
    _prevApiMinLevel := _minLevel;
    _bootSynced := true;
  END_IF;

  IF apiMinLevel <> _prevApiMinLevel THEN
    _minLevel := apiMinLevel;
  ELSIF minLevel <> _prevInMinLevel THEN
    _minLevel := minLevel;
  END_IF;

  internalSensor.in := in;
  internalSensor.minLevel := _minLevel;
  internalSensor.filterTime := filterTime;
  internalSensor.name := name;

  internalSensor();

  out := internalSensor.out;
  value := internalSensor.in;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiOut := out;
  apiValue := value;

  apiMinLevel := _minLevel;
  _prevApiMinLevel := _minLevel;
  _prevInMinLevel := minLevel;

END_FUNCTION_BLOCK
