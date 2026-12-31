(* Hardware wrapper for Tecomat CIB module C-IT-0200S (2x DI wall switch + 2x AI).
   Exposes button 1 (DI1) and button 2 (DI2) via fb_HAButton under one Home Assistant device
   and passes through the two analog inputs (AI1/AI2) and their validity flags for optional sensors.
   Requires: entities/fb_HAButton.ST, IOConfigurator TCIB_C_IT_0200S_IN. *)

FUNCTION_BLOCK fb_HACIT0200S
  VAR_INPUT
    name        : string [48];        (* module device name shown in HA *)
    area        : string [32] := '';  (* optional HA room / suggested_area *)
    modulein    : TCIB_C_IT_0200S_IN; (* CIB module input struct from IOConfigurator *)
    pressTime   : time := T#750ms;    (* hold duration separating short click from long press *)
    button1Name : string [48] := '';  (* optional button 1 (DI1) display name; blank = name + ' button 1' *)
    button2Name : string [48] := '';  (* optional button 2 (DI2) display name; blank = name + ' button 2' *)
  END_VAR
  VAR_OUTPUT
    button1Click : bool; (* 1-scan pulse on button 1 (DI1) short click or HA virtual click *)
    button1Press : bool; (* TRUE while button 1 (DI1) long press is active *)
    button2Click : bool; (* 1-scan pulse on button 2 (DI2) short click or HA virtual click *)
    button2Press : bool; (* TRUE while button 2 (DI2) long press is active *)
    ai1          : real; (* raw analog input 1 value from modulein.AI1 *)
    ai2          : real; (* raw analog input 2 value from modulein.AI2 *)
    ai1Valid     : bool; (* analog input 1 validity flag from modulein.STAT.VLD1 *)
    ai2Valid     : bool; (* analog input 2 validity flag from modulein.STAT.VLD2 *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    button1 : fb_HAButton; (* digital input 1 HA button wired to DI1 *)
    button2 : fb_HAButton; (* digital input 2 HA button wired to DI2 *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
    _b1Name : string [48];
    _b2Name : string [48];
  END_VAR

  apiName := name;
  apiArea := area;

  IF button1Name <> '' THEN
    _b1Name := button1Name;
  ELSE
    _b1Name := name + ' button 1';
  END_IF;

  IF button2Name <> '' THEN
    _b2Name := button2Name;
  ELSE
    _b2Name := name + ' button 2';
  END_IF;

  button1(
    in        := modulein.DI.DI1,
    pressTime := pressTime,
    name      := _b1Name,
    area      := area,
    click     => button1Click,
    press     => button1Press
  );

  button2(
    in        := modulein.DI.DI2,
    pressTime := pressTime,
    name      := _b2Name,
    area      := area,
    click     => button2Click,
    press     => button2Press
  );

  ai1      := modulein.AI1;
  ai2      := modulein.AI2;
  ai1Valid := modulein.STAT.VLD1;
  ai2Valid := modulein.STAT.VLD2;

END_FUNCTION_BLOCK
