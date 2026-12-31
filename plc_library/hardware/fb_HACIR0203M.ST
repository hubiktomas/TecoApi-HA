(* Minimalist hardware wrapper for Tecomat CIB module C-IR-0203M (2x DI, 2x relay DO, 2x AI, 1x AO).
   Wires DI1/DI2 -> button1/button2 (fb_HAButton), relay1/relay2 (fb_HARelay) -> DO1/DO2,
   and passes through AI1/AI2 + validity flags and AO1 without duplicating child FB pins.
   Configure or wire child entities directly via ST dot-access before calling this block
   (e.g. cir.relay1.name := 'Light'; cir.relay1.entityType := 'light'; cir.relay1.relayToggle := cir.button1.click;).
   Requires: entities/fb_HAButton.ST, entities/fb_HARelay.ST, IOConfigurator TCIB_C_IR_0203M_IN/OUT. *)

FUNCTION_BLOCK fb_HACIR0203M
  VAR_INPUT
    name     : string [48];        (* module device name shown in HA *)
    area     : string [32] := '';  (* optional HA room / suggested_area *)
    modulein : TCIB_C_IR_0203M_IN; (* CIB module input struct from IOConfigurator *)
    ao1      : real := 0.0;        (* analog output 1 value written to moduleout.AO1 *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_IR_0203M_OUT; (* CIB module output struct; wire to IOConfigurator OUT *)
    ai1       : real;                (* raw analog input 1 value from modulein.AI1 *)
    ai2       : real;                (* raw analog input 2 value from modulein.AI2 *)
    ai1Valid  : bool;                (* analog input 1 validity flag from modulein.STAT.VLD1 *)
    ai2Valid  : bool;                (* analog input 2 validity flag from modulein.STAT.VLD2 *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    button1 : fb_HAButton; (* digital input 1 HA button wired to DI1 *)
    button2 : fb_HAButton; (* digital input 2 HA button wired to DI2 *)
    relay1  : fb_HARelay;  (* digital output 1 HA relay wired to DO1 *)
    relay2  : fb_HARelay;  (* digital output 2 HA relay wired to DO2 *)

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

  IF relay1.name = '' THEN
    relay1.name := name + ' relay 1';
  END_IF;
  IF relay1.area = '' THEN
    relay1.area := area;
  END_IF;
  relay1(out => moduleout.DOs.DO1);

  IF relay2.name = '' THEN
    relay2.name := name + ' relay 2';
  END_IF;
  IF relay2.area = '' THEN
    relay2.area := area;
  END_IF;
  relay2(out => moduleout.DOs.DO2);

  moduleout.AO1 := ao1;
  ai1      := modulein.AI1;
  ai2      := modulein.AI2;
  ai1Valid := modulein.STAT.VLD1;
  ai2Valid := modulein.STAT.VLD2;

END_FUNCTION_BLOCK
