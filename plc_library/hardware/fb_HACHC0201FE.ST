(* Turnkey CIB wrapper for Tecomat C-HC-0201F-E proportional heating actuator.
   Minimalist hardware wrapper: wires CIB modulein / moduleout and exposes child
   fb_HAValve (valve) and fb_HASensorTemp (internalTemp) for direct ST dot-access
   without duplicating child pins (e.g. myValve.internalTemp.offset, myValve.valve.run). *)

FUNCTION_BLOCK fb_HACHC0201FE
  VAR_INPUT
    name        : string [48];          (* actuator device display name shown in HA *)
    setPosition : real := 50.0;         (* target opening [0..100%] from fb_HAHeatingManager *)
    modulein    : TCIB_C_HC_0201F_E_IN; (* CIB module input struct from IOConfigurator *)
    area        : string [32] := '';    (* optional HA room / suggested_area, e.g. 'Study' *)
  END_VAR
  VAR_OUTPUT
    moduleout   : TCIB_C_HC_0201F_E_OUT; (* CIB module output struct; sets VCONT.POSITION *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    valve        : fb_HAValve;      (* proportional 0..100% valve entity *)
    internalTemp : fb_HASensorTemp; (* actuator internal temperature sensor *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA suggested_area *)
  END_VAR
  VAR_TEMP
  END_VAR

  apiName := name;
  apiArea := area;

  IF internalTemp.name = '' THEN
    internalTemp.name := name + ' internal temp';
  END_IF;
  internalTemp(in := modulein.iTHERM);

  IF valve.name = '' THEN
    valve.name := name;
  END_IF;
  valve(
    setPosition       := setPosition,
    runIn             := modulein.VSTAT.RUN,
    currentPositionIn := modulein.VSTAT.POSITION,
    out               => moduleout.VCONT.POSITION
  );

END_FUNCTION_BLOCK
