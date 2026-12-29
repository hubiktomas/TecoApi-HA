(* Universal tank / cistern depth sensor [cm] with 1st-order EMA low-pass filtering.
   HA entity unlocked: distance sensor [cm]. *)

FUNCTION_BLOCK fb_HASensorDepth
  VAR_INPUT
    in         : real;              (* raw depth / water level reading [cm] *)
    filterTime : time := T#5s;      (* 1st-order filter time constant; T#0s disables filtering *)
    name       : string [48];       (* display name shown in HA *)
    area       : string [32] := ''; (* optional HA room / suggested_area *)
    icon       : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out        : real;              (* smoothed depth reading [cm] *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName  {PUBLIC_API} : string [48];              (* [R] display name *)
    apiType  {PUBLIC_API} : string [16] := 'sensor';  (* [R] HA platform type *)
    apiClass {PUBLIC_API} : string [16] := 'distance'; (* [R] HA SensorDeviceClass *)
    apiArea  {PUBLIC_API} : string [32];              (* [R] HA suggested_area *)
    apiIcon  {PUBLIC_API} : string [32];              (* [R] custom MDI icon *)

    apiValue {PUBLIC_API} : real;                     (* [R] smoothed depth [cm] *)
    apiUnits {PUBLIC_API} : string [16] := 'cm';      (* [R] engineering unit *)

    _filtered    : real := 0.0;
    _initialized : bool := false;
    _sampleTick  : TON;
  END_VAR
  VAR_TEMP
    _tauSec : real;
    _alpha  : real;
  END_VAR

  _tauSec := UDINT_TO_REAL(TIME_TO_UDINT(filterTime)) / 1000.0;
  _sampleTick(IN := NOT _sampleTick.Q, PT := T#100ms);

  IF (NOT _initialized) OR (_tauSec <= 0.1) THEN
    _filtered := in;
    _initialized := true;
  ELSIF _sampleTick.Q THEN
    _alpha := 0.1 / (_tauSec + 0.1);
    _filtered := _filtered + (_alpha * (in - _filtered));
  END_IF;

  out := _filtered;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiValue := out;

END_FUNCTION_BLOCK
