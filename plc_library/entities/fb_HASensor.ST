(* Generic analog sensor exposing any REAL value with full HA Energy Dashboard metadata.
   Ideal for power/energy meters (e.g. C-EM-0401M), voltage, current, frequency, or flow.
   HA entity unlocked: sensor. *)

FUNCTION_BLOCK fb_HASensor
  VAR_INPUT
    in         : real;                          (* raw measured analog value *)
    units      : string [16];                   (* engineering unit, e.g. 'W', 'kWh', 'V', 'A', 'Hz' *)
    class      : string [48];                   (* HA SensorDeviceClass, e.g. 'power', 'energy', 'voltage' *)
    name       : string [48];                   (* display name shown in HA *)
    stateClass : string [24] := 'measurement';  (* HA state_class: 'measurement', 'total', 'total_increasing' *)
    precision  : usint := 2;                    (* HA suggested_display_precision *)
    area       : string [32] := '';             (* optional HA room / suggested_area *)
    icon       : string [32] := '';             (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out        : real;                          (* pass-through copy of in *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName       {PUBLIC_API} : string [48];            (* [R] display name *)
    apiType       {PUBLIC_API} : string [16] := 'sensor'; (* [R] HA platform type *)
    apiClass      {PUBLIC_API} : string [48];            (* [R] HA SensorDeviceClass *)
    apiStateClass {PUBLIC_API} : string [24];            (* [R] HA SensorStateClass *)
    apiPrecision  {PUBLIC_API} : usint;                  (* [R] HA display precision *)
    apiArea       {PUBLIC_API} : string [32];            (* [R] HA suggested_area *)
    apiIcon       {PUBLIC_API} : string [32];            (* [R] custom MDI icon *)

    apiValue      {PUBLIC_API} : real;                   (* [R] live sensor value *)
    apiUnits      {PUBLIC_API} : string [16];            (* [R] engineering unit *)
  END_VAR
  VAR_TEMP
  END_VAR

  out := in;

  apiName := name;
  apiClass := class;
  apiStateClass := stateClass;
  apiPrecision := precision;
  apiArea := area;
  apiIcon := icon;

  apiValue := out;
  apiUnits := units;

END_FUNCTION_BLOCK
