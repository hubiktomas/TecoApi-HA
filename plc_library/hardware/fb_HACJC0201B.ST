(* Hardware wrapper for Tecomat CIB blind/jalousie actuator C-JC-0201B.
   Wires DI1 (UP) and DI2 (DOWN) through zero-API fb_HALocalButton instances into fb_HAJalousie
   and drives moduleout.DOs.DO1u / DO1d directly.
   Using fb_HALocalButton keeps local blind wall buttons out of TecoApi.pub (saving 14 vars per module)
   while exposing full Home Assistant cover control (open/close/stop/tilt/position/block).
   Requires: entities/fb_HAJalousie.ST, entities/fb_HALocalButton.ST, IOConfigurator TCIB_C_JC_0201B_IN/OUT. *)

FUNCTION_BLOCK fb_HACJC0201B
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
    pressTime : time := T#750ms;         (* hold threshold separating slat step (click) from full run (press) *)
    block     : bool := false;           (* external hardware/wind/rain movement block *)
    stop      : bool R_EDGE;             (* external stop rising edge *)
    ctrUp     : bool R_EDGE;             (* central UP rising edge *)
    ctrDw     : bool R_EDGE;             (* central DOWN rising edge *)
    modulein  : TCIB_C_JC_0201B_IN;      (* CIB module input struct from IOConfigurator *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_JC_0201B_OUT; (* CIB module output struct; wire to IOConfigurator OUT *)
    posit     : usint;               (* estimated position: 0 = fully up/open .. 100 = fully down/closed *)
    sig       : bool;                (* TRUE while motor is moving *)
    sigUp     : bool;                (* TRUE at upper end-stop *)
    sigDw     : bool;                (* TRUE at lower end-stop *)
    upClick   : bool;                (* local UP button (DI1) short-click pulse *)
    upPress   : bool;                (* local UP button (DI1) long-press state *)
    dwClick   : bool;                (* local DOWN button (DI2) short-click pulse *)
    dwPress   : bool;                (* local DOWN button (DI2) long-press state *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    jalousie    : fb_HAJalousie;    (* HA-exposed blind/cover controller *)
    buttonLeft  : fb_HALocalButton; (* local DOWN wall button wired to DI2 (0 PUBLIC_API vars) *)
    buttonRight : fb_HALocalButton; (* local UP wall button wired to DI1 (0 PUBLIC_API vars) *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
  END_VAR

  apiName := name;
  apiArea := area;

  buttonLeft(
    in        := modulein.DI.DI2,
    pressTime := pressTime,
    name      := name + ' down',
    click     => dwClick,
    press     => dwPress
  );

  buttonRight(
    in        := modulein.DI.DI1,
    pressTime := pressTime,
    name      := name + ' up',
    click     => upClick,
    press     => upPress
  );

  jalousie(
    rotUp     := upClick,
    up        := upPress,
    rotDw     := dwClick,
    dw        := dwPress,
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
    outUp     => moduleout.DOs.DO1u,
    outDw     => moduleout.DOs.DO1d,
    sig       => sig,
    sigUp     => sigUp,
    sigDw     => sigDw,
    posit     => posit
  );

END_FUNCTION_BLOCK
