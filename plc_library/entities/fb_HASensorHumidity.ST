(* Relative humidity sensor wrapper over fb_iSensorHumidity.
   HA entity unlocked: humidity sensor [%]. *)

FUNCTION_BLOCK fb_HASensorHumidity
  VAR_INPUT
    in   : real;              (* raw relative humidity reading [%] *)
    name : string [48];       (* display name shown in HA *)
    area : string [32] := ''; (* optional HA room / suggested_area *)
    icon : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    out  : real;              (* relative humidity output [%] *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName  {PUBLIC_API} : string [48];              (* [R] display name *)
    apiType  {PUBLIC_API} : string [16] := 'sensor';  (* [R] HA platform type *)
    apiClass {PUBLIC_API} : string [16] := 'humidity'; (* [R] HA SensorDeviceClass *)
    apiArea  {PUBLIC_API} : string [32];              (* [R] HA suggested_area *)
    apiIcon  {PUBLIC_API} : string [32];              (* [R] custom MDI icon *)

    apiValue {PUBLIC_API} : real;                     (* [R] relative humidity [%] *)
    apiUnits {PUBLIC_API} : string [16] := '%';       (* [R] engineering unit *)

    internalSensor : fb_iSensorHumidity;
  END_VAR
  VAR_TEMP
  END_VAR

  internalSensor.in := in;
  internalSensor.name := name;
  internalSensor();

  out := internalSensor.out;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiValue := out;

END_FUNCTION_BLOCK
