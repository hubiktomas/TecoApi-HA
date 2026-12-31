(* Minimalist hardware wrapper for Tecomat CIB module C-IT-0200S (2x DI wall switch + 2x AI).
   Wires DI1/DI2 -> button1/button2 (fb_HAButton) and passes through AI1/AI2 + validity flags
   without duplicating child FB pins. Customize or read child buttons directly via ST dot-access
   (e.g. cit.button1.name := 'Bedside 1'; light.lightToggle := cit.button1.click;).
   Requires: entities/fb_HAButton.ST, IOConfigurator TCIB_C_IT_0200S_IN. *)

FUNCTION_BLOCK fb_HACIT0200S
  VAR_INPUT
    name     : string [48];        (* module device name shown in HA *)
    area     : string [32] := '';  (* optional HA room / suggested_area *)
    modulein : TCIB_C_IT_0200S_IN; (* CIB module input struct from IOConfigurator *)
  END_VAR
  VAR_OUTPUT
    ai1      : real; (* raw analog input 1 value from modulein.AI1 *)
    ai2      : real; (* raw analog input 2 value from modulein.AI2 *)
    ai1Valid : bool; (* analog input 1 validity flag from modulein.STAT.VLD1 *)
    ai2Valid : bool; (* analog input 2 validity flag from modulein.STAT.VLD2 *)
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
  END_VAR

  apiName := name;
  apiArea := area;

  IF button1.name = '' THEN
    button1.name := name + ' button 1';
  END_IF;
  IF button1.area = '' THEN
    button1.area := area;
  END_IF;
  button1(in := modulein.DI.DI1);

  IF button2.name = '' THEN
    button2.name := name + ' button 2';
  END_IF;
  IF button2.area = '' THEN
    button2.area := area;
  END_IF;
  button2(in := modulein.DI.DI2);

  ai1      := modulein.AI1;
  ai2      := modulein.AI2;
  ai1Valid := modulein.STAT.VLD1;
  ai2Valid := modulein.STAT.VLD2;

END_FUNCTION_BLOCK
