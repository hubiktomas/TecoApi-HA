(* Hardware wrapper for Tecomat CIB module C-IR-0203M (2x DI, 2x relay DO, 2x AI, 1x AO).
   Combines two fb_HAButton inputs and two fb_HARelay outputs under one Home Assistant device.
   Requires: entities/fb_HAButton.ST, entities/fb_HARelay.ST, IOConfigurator TCIB_C_IR_0203M_IN/OUT. *)

FUNCTION_BLOCK fb_HACIR0203M
  VAR_INPUT
    name            : string [48];               (* module device name shown in HA *)
    area            : string [32] := '';         (* optional HA room / suggested_area *)
    modulein        : TCIB_C_IR_0203M_IN;        (* CIB module input struct from IOConfigurator *)
    pressTime       : time := T#750ms;           (* hold duration separating short click from long press *)
    button1Name     : string [48] := '';         (* optional button 1 (DI1) display name; blank = name + ' button 1' *)
    button2Name     : string [48] := '';         (* optional button 2 (DI2) display name; blank = name + ' button 2' *)
    relay1Name      : string [48] := '';         (* optional relay 1 display name; blank = name + ' relay 1' *)
    relay1Type      : string [16] := 'switch';   (* relay 1 HA platform: 'switch' or 'light' *)
    relay1Class     : string [16] := 'switch';   (* relay 1 HA device class: 'switch', 'outlet', or 'onoff' *)
    relay1Icon      : string [32] := '';         (* optional MDI icon for relay 1 *)
    relay1On        : bool R_EDGE;               (* rising edge turns relay 1 ON *)
    relay1Off       : bool R_EDGE;               (* rising edge turns relay 1 OFF *)
    relay1Toggle    : bool R_EDGE;               (* rising edge toggles relay 1 *)
    relay1Reset     : bool R_EDGE;               (* central-off rising edge for relay 1 *)
    relay1PulseTime : time := T#0s;              (* optional timed pulse duration for relay 1; T#0s = disabled *)
    relay2Name      : string [48] := '';         (* optional relay 2 display name; blank = name + ' relay 2' *)
    relay2Type      : string [16] := 'switch';   (* relay 2 HA platform: 'switch' or 'light' *)
    relay2Class     : string [16] := 'switch';   (* relay 2 HA device class: 'switch', 'outlet', or 'onoff' *)
    relay2Icon      : string [32] := '';         (* optional MDI icon for relay 2 *)
    relay2On        : bool R_EDGE;               (* rising edge turns relay 2 ON *)
    relay2Off       : bool R_EDGE;               (* rising edge turns relay 2 OFF *)
    relay2Toggle    : bool R_EDGE;               (* rising edge toggles relay 2 *)
    relay2Reset     : bool R_EDGE;               (* central-off rising edge for relay 2 *)
    relay2PulseTime : time := T#0s;              (* optional timed pulse duration for relay 2; T#0s = disabled *)
    ao1             : real := 0.0;               (* analog output 1 value written to moduleout.AO1 *)
  END_VAR
  VAR_OUTPUT
    moduleout : TCIB_C_IR_0203M_OUT; (* CIB module output struct; wire to IOConfigurator OUT *)
    button1Click : bool;                (* 1-scan pulse on button 1 (DI1) short click or HA virtual click *)
    button1Press : bool;                (* TRUE while button 1 (DI1) long press is active *)
    button2Click : bool;                (* 1-scan pulse on button 2 (DI2) short click or HA virtual click *)
    button2Press : bool;                (* TRUE while button 2 (DI2) long press is active *)
    relay1Out : bool;                (* live relay 1 output state *)
    relay2Out : bool;                (* live relay 2 output state *)
    ai1       : real;                (* raw analog input 1 value from modulein.AI1 *)
    ai2       : real;                (* raw analog input 2 value from modulein.AI2 *)
    ai1Valid  : bool;                (* analog input 1 validity flag from modulein.STAT.VLD1 *)
    ai2Valid  : bool;                (* analog input 2 validity flag from modulein.STAT.VLD2 *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    button1 : fb_HAButton; (* digital input 1 HA button *)
    button2 : fb_HAButton; (* digital input 2 HA button *)
    relay1  : fb_HARelay;  (* digital output 1 HA relay *)
    relay2  : fb_HARelay;  (* digital output 2 HA relay *)

    apiName {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea {PUBLIC_API} : string [32]; (* [R] HA room / suggested_area *)
  END_VAR
  VAR_TEMP
    _b1Name : string [48];
    _b2Name : string [48];
    _r1Name : string [48];
    _r2Name : string [48];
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

  IF relay1Name <> '' THEN
    _r1Name := relay1Name;
  ELSE
    _r1Name := name + ' relay 1';
  END_IF;

  IF relay2Name <> '' THEN
    _r2Name := relay2Name;
  ELSE
    _r2Name := name + ' relay 2';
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

  relay1(
    relayOn     := relay1On,
    relayOff    := relay1Off,
    relayToggle := relay1Toggle,
    relayReset  := relay1Reset,
    pulseTime   := relay1PulseTime,
    name        := _r1Name,
    entityType  := relay1Type,
    class       := relay1Class,
    area        := area,
    icon        := relay1Icon,
    out         => relay1Out
  );

  relay2(
    relayOn     := relay2On,
    relayOff    := relay2Off,
    relayToggle := relay2Toggle,
    relayReset  := relay2Reset,
    pulseTime   := relay2PulseTime,
    name        := _r2Name,
    entityType  := relay2Type,
    class       := relay2Class,
    area        := area,
    icon        := relay2Icon,
    out         => relay2Out
  );

  moduleout.DOs.DO1 := relay1Out;
  moduleout.DOs.DO2 := relay2Out;
  moduleout.AO1     := ao1;

  ai1      := modulein.AI1;
  ai2      := modulein.AI2;
  ai1Valid := modulein.STAT.VLD1;
  ai2Valid := modulein.STAT.VLD2;

END_FUNCTION_BLOCK
