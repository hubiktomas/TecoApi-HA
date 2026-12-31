(* Minimalist multi-switch blind/jalousie controller for Tecomat C-JC-0201B (or any 2-relay output).
   Combines up to 3 physical UP/DOWN button pairs (from fb_HALocalButton or fb_HAButton)
   into a single fb_HAJalousie instance and drives moduleout.DOs.DO1u / DO1d directly.
   Configure timing/class/block/central commands directly on the child jalousie via ST dot-access
   (e.g. blind.jalousie.upDwTime := T#60s; blind.jalousie.class := 'shutter';).
   Uses direct BOOL inputs (defaulting to FALSE) instead of PTR_TO POU pointers for null-safety.
   Requires: entities/fb_HAJalousie.ST, IOConfigurator TCIB_C_JC_0201B_OUT. *)

FUNCTION_BLOCK fb_HAJalousieController
  VAR_INPUT
    name     : string [48];        (* blind/cover display name shown in HA *)
    area     : string [32] := '';  (* optional HA room / suggested_area *)
    upClick1 : bool := false;      (* switch 1 UP short click -> slat step up *)
    upPress1 : bool := false;      (* switch 1 UP long press -> run fully up *)
    dwClick1 : bool := false;      (* switch 1 DOWN short click -> slat step down *)
    dwPress1 : bool := false;      (* switch 1 DOWN long press -> run fully down *)
    upClick2 : bool := false;      (* optional switch 2 UP short click *)
    upPress2 : bool := false;      (* optional switch 2 UP long press *)
    dwClick2 : bool := false;      (* optional switch 2 DOWN short click *)
    dwPress2 : bool := false;      (* optional switch 2 DOWN long press *)
    upClick3 : bool := false;      (* optional switch 3 UP short click *)
    upPress3 : bool := false;      (* optional switch 3 UP long press *)
    dwClick3 : bool := false;      (* optional switch 3 DOWN short click *)
    dwPress3 : bool := false;      (* optional switch 3 DOWN long press *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_JC_0201B_OUT; (* CIB C-JC-0201B output struct (DO1u / DO1d) *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    jalousie : fb_HAJalousie; (* HA-exposed blind/cover controller *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
  END_VAR

  apiName := name;
  apiArea := area;

  IF jalousie.name = '' THEN
    jalousie.name := name;
  END_IF;
  IF jalousie.area = '' THEN
    jalousie.area := area;
  END_IF;
  jalousie(
    rotUp := upClick1 OR upClick2 OR upClick3,
    up    := upPress1 OR upPress2 OR upPress3,
    rotDw := dwClick1 OR dwClick2 OR dwClick3,
    dw    := dwPress1 OR dwPress2 OR dwPress3,
    outUp => moduleout.DOs.DO1u,
    outDw => moduleout.DOs.DO1d
  );

END_FUNCTION_BLOCK
