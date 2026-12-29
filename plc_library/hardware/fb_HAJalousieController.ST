(* Multi-switch blind/jalousie controller for Tecomat C-JC-0201B (or any 2-relay output).
   Combines up to 3 physical UP/DOWN button pairs (from fb_HALocalButton or fb_HAButton)
   into a single fb_HAJalousie instance and drives moduleout.DOs.DO1u / DO1d plus outUp / outDw.
   Uses direct BOOL inputs (defaulting to FALSE) instead of PTR_TO POU pointers so unused button
   inputs are 100% safe and cannot cause NULL-pointer runtime faults.
   Requires: entities/fb_HAJalousie.ST, IOConfigurator TCIB_C_JC_0201B_OUT. *)

FUNCTION_BLOCK fb_HAJalousieController
  VAR_INPUT
    name      : string [48];             (* blind/cover display name shown in HA *)
    area      : string [32] := '';       (* optional HA room / suggested_area *)
    class     : string [16] := 'blind';  (* HA cover device class: 'blind', 'shutter', 'window', 'awning' *)
    icon      : string [32] := '';       (* optional MDI icon *)
    upDwTime  : time := T#70s;           (* full top-to-bottom motor travel time *)
    rotTime   : time := T#0.5s;          (* default slat tilt step duration *)
    rotTimeUp : time := T#0s;            (* optional asymmetric UP slat tilt step duration; T#0s = use rotTime *)
    rotTimeDw : time := T#0s;            (* optional asymmetric DOWN slat tilt step duration; T#0s = use rotTime *)
    pauseTime : time := T#1.0s;          (* motor reversal dead time *)
    ctrTime   : time := T#1.0s;          (* staggered central command start delay *)
    block     : bool := false;           (* external hardware/wind/rain movement block *)
    stop      : bool R_EDGE;             (* external stop rising edge *)
    ctrUp     : bool R_EDGE;             (* central UP rising edge *)
    ctrDw     : bool R_EDGE;             (* central DOWN rising edge *)
    upClick1  : bool := false;           (* switch 1 UP short click -> slat step up *)
    upPress1  : bool := false;           (* switch 1 UP long press -> run fully up *)
    dwClick1  : bool := false;           (* switch 1 DOWN short click -> slat step down *)
    dwPress1  : bool := false;           (* switch 1 DOWN long press -> run fully down *)
    upClick2  : bool := false;           (* optional switch 2 UP short click *)
    upPress2  : bool := false;           (* optional switch 2 UP long press *)
    dwClick2  : bool := false;           (* optional switch 2 DOWN short click *)
    dwPress2  : bool := false;           (* optional switch 2 DOWN long press *)
    upClick3  : bool := false;           (* optional switch 3 UP short click *)
    upPress3  : bool := false;           (* optional switch 3 UP long press *)
    dwClick3  : bool := false;           (* optional switch 3 DOWN short click *)
    dwPress3  : bool := false;           (* optional switch 3 DOWN long press *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_JC_0201B_OUT; (* CIB C-JC-0201B output struct (DO1u / DO1d) *)
    outUp     : bool;                (* motor UP relay output (mirrors moduleout.DOs.DO1u) *)
    outDw     : bool;                (* motor DOWN relay output (mirrors moduleout.DOs.DO1d) *)
    posit     : usint;               (* estimated position: 0 = fully up/open .. 100 = fully down/closed *)
    sig       : bool;                (* TRUE while motor is moving *)
    sigUp     : bool;                (* TRUE at upper end-stop *)
    sigDw     : bool;                (* TRUE at lower end-stop *)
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

  jalousie(
    rotUp     := upClick1 OR upClick2 OR upClick3,
    up        := upPress1 OR upPress2 OR upPress3,
    rotDw     := dwClick1 OR dwClick2 OR dwClick3,
    dw        := dwPress1 OR dwPress2 OR dwPress3,
    block     := block,
    stop      := stop,
    ctrUp     := ctrUp,
    ctrDw     := ctrDw,
    upDwTime  := upDwTime,
    rotTime   := rotTime,
    rotTimeUp := rotTimeUp,
    rotTimeDw := rotTimeDw,
    pauseTime := pauseTime,
    ctrTime   := ctrTime,
    name      := name,
    class     := class,
    area      := area,
    icon      := icon,
    outUp     => outUp,
    outDw     => outDw,
    sig       => sig,
    sigUp     => sigUp,
    sigDw     => sigDw,
    posit     => posit
  );

  moduleout.DOs.DO1u := outUp;
  moduleout.DOs.DO1d := outDw;

END_FUNCTION_BLOCK
