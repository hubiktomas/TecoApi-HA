(* Turnkey CIB wrapper for Tecomat C-HC-0201F-E proportional heating actuator.
   Combines fb_HAValve + internal temperature fb_HASensorTemp into one HA device. *)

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
    valve        : fb_HAValve;
    internalTemp : fb_HASensorTemp;

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA suggested_area *)
  END_VAR
  VAR_TEMP
  END_VAR

  apiName := name;
  apiArea := area;

  internalTemp(
    in := modulein.iTHERM,
    name := name + ' internal temp'
  );

  valve(
    setPosition := setPosition,
    name := name,
    runIn := modulein.VSTAT.RUN,
    currentPositionIn := modulein.VSTAT.POSITION,
    out => moduleout.VCONT.POSITION
  );

END_FUNCTION_BLOCK
