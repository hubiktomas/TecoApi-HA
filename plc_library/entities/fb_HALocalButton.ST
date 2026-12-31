(* Lightweight local wall button WITHOUT {PUBLIC_API} or {PUBLIC_IFOX} variables.
   Drop-in replacement for fb_HAButton for physical switches that only drive
   local PLC logic (e.g. blind/shutter buttons or wall-display buttons) and do
   not need to be exposed to Home Assistant or iFoxtrot.

   Saves 9 {PUBLIC_API} vars (TecoApi.pub), 4 {PUBLIC_IFOX} vars (iFoxtrot.pub),
   and RETAIN RAM per button while preserving the exact fb_HAButton interface. *)

FUNCTION_BLOCK fb_HALocalButton
  VAR_INPUT
    in        : bool;               (* physical push-button digital input: TRUE = pressed *)
    pressTime : time := T#750ms;    (* hold duration separating short click from long press *)
    name      : string [48];        (* local descriptive name; not exposed over API *)
    area      : string [32] := '';  (* optional compatibility pin matching fb_HAButton; not exposed *)
    icon      : string [32] := '';  (* optional compatibility pin matching fb_HAButton; not exposed *)
  END_VAR
  VAR_OUTPUT
    out      : bool;  (* raw copy of physical input *)
    click    : bool;  (* 1-scan TRUE pulse on short physical click *)
    press    : bool;  (* TRUE while held longer than pressTime *)
    clickCnt : usint; (* wrapping 0..255 short-click counter *)
    pressCnt : usint; (* wrapping 0..255 long-press counter *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    internalButton : fb_Button1;
    _clickCnt      : usint := 0;
    _pressCnt      : usint := 0;
    _prevPress     : bool := false;
  END_VAR
  VAR_TEMP
  END_VAR

  internalButton.in := in;
  internalButton.pressTime := pressTime;
  internalButton();

  out := internalButton.out;
  click := internalButton.click;
  press := internalButton.press;

  IF click THEN
    _clickCnt := _clickCnt + 1;
  END_IF;
  IF press AND (NOT _prevPress) THEN
    _pressCnt := _pressCnt + 1;
  END_IF;
  _prevPress := press;

  clickCnt := _clickCnt;
  pressCnt := _pressCnt;

END_FUNCTION_BLOCK
