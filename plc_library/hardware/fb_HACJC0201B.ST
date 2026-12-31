(* Minimalist hardware wrapper for Tecomat CIB blind/jalousie actuator C-JC-0201B.
   Wires DI1 (UP) and DI2 (DOWN) through zero-API fb_HALocalButton instances into fb_HAJalousie
   and drives moduleout.DOs.DO1u / DO1d directly without duplicating child jalousie pins.
   Configure timing/class/block/central commands directly on the child jalousie via ST dot-access
   (e.g. blind.jalousie.upDwTime := T#45s; blind.jalousie.block := windAlarm;).
   Requires: entities/fb_HAJalousie.ST, entities/fb_HALocalButton.ST, IOConfigurator TCIB_C_JC_0201B_IN/OUT. *)

FUNCTION_BLOCK fb_HACJC0201B
  VAR_INPUT
    name     : string [48];        (* blind/cover display name shown in HA *)
    area     : string [32] := '';  (* optional HA room / suggested_area *)
    modulein : TCIB_C_JC_0201B_IN; (* CIB module input struct from IOConfigurator *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_JC_0201B_OUT; (* CIB module output struct; wire to IOConfigurator OUT *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    jalousie : fb_HAJalousie;    (* HA-exposed blind/cover controller *)
    buttonUp : fb_HALocalButton; (* local UP wall button wired to DI1 (0 PUBLIC_API vars) *)
    buttonDw : fb_HALocalButton; (* local DOWN wall button wired to DI2 (0 PUBLIC_API vars) *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
  END_VAR

  apiName := name;
  apiArea := area;

  IF buttonUp.name = '' THEN
    buttonUp.name := name + ' up';
  END_IF;
  buttonUp(in := modulein.DI.DI1);

  IF buttonDw.name = '' THEN
    buttonDw.name := name + ' down';
  END_IF;
  buttonDw(in := modulein.DI.DI2);

  IF jalousie.name = '' THEN
    jalousie.name := name;
  END_IF;
  IF jalousie.area = '' THEN
    jalousie.area := area;
  END_IF;
  jalousie(
    rotUp := buttonUp.click,
    up    := buttonUp.press,
    rotDw := buttonDw.click,
    dw    := buttonDw.press,
    outUp => moduleout.DOs.DO1u,
    outDw => moduleout.DOs.DO1d
  );

END_FUNCTION_BLOCK
