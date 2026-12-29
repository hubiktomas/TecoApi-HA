(* Hardware wrapper for Tecomat CIB module C-IT-0200S (2x DI wall switch + 2x AI).
   Exposes left (DI2) and right (DI1) push-buttons via fb_HAButton under one Home Assistant device
   and passes through the two analog inputs (AI1/AI2) and their validity flags for optional sensors.
   Requires: entities/fb_HAButton.ST, IOConfigurator TCIB_C_IT_0200S_IN. *)

FUNCTION_BLOCK fb_HACIT0200S
  VAR_INPUT
    name      : string [48];        (* module device name shown in HA *)
    area      : string [32] := '';  (* optional HA room / suggested_area *)
    modulein  : TCIB_C_IT_0200S_IN; (* CIB module input struct from IOConfigurator *)
    pressTime : time := T#750ms;    (* hold duration separating short click from long press *)
    leftName  : string [48] := '';  (* optional left button (DI2) display name; blank = name + ' button left' *)
    rightName : string [48] := '';  (* optional right button (DI1) display name; blank = name + ' button right' *)
  END_VAR
  VAR_OUTPUT
    leftClick  : bool; (* 1-scan pulse on left button (DI2) short click or HA virtual click *)
    leftPress  : bool; (* TRUE while left button (DI2) long press is active *)
    rightClick : bool; (* 1-scan pulse on right button (DI1) short click or HA virtual click *)
    rightPress : bool; (* TRUE while right button (DI1) long press is active *)
    ai1        : real; (* raw analog input 1 value from modulein.AI1 *)
    ai2        : real; (* raw analog input 2 value from modulein.AI2 *)
    ai1Valid   : bool; (* analog input 1 validity flag from modulein.STAT.VLD1 *)
    ai2Valid   : bool; (* analog input 2 validity flag from modulein.STAT.VLD2 *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    buttonLeft  : fb_HAButton; (* left push-button wired to DI2 *)
    buttonRight : fb_HAButton; (* right push-button wired to DI1 *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
    _lName : string [48];
    _rName : string [48];
  END_VAR

  apiName := name;
  apiArea := area;

  IF leftName <> '' THEN
    _lName := leftName;
  ELSE
    _lName := name + ' button left';
  END_IF;

  IF rightName <> '' THEN
    _rName := rightName;
  ELSE
    _rName := name + ' button right';
  END_IF;

  buttonLeft(
    in        := modulein.DI.DI2,
    pressTime := pressTime,
    name      := _lName,
    click     => leftClick,
    press     => leftPress
  );

  buttonRight(
    in        := modulein.DI.DI1,
    pressTime := pressTime,
    name      := _rName,
    click     => rightClick,
    press     => rightPress
  );

  ai1      := modulein.AI1;
  ai2      := modulein.AI2;
  ai1Valid := modulein.STAT.VLD1;
  ai2Valid := modulein.STAT.VLD2;

END_FUNCTION_BLOCK
