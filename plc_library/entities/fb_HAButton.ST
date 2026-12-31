(* Home Assistant-exposed wall button wrapper over fb_Button1 + fb_iButton.
   - Physical clicks/presses increment wrap-safe USINT counters for HA EventEntity.
   - HA can pulse apiClick / apiPress to trigger identical virtual button actions in PLC.
   - For local-only blind/display switches, use fb_HALocalButton to save TecoApi.pub space. *)

FUNCTION_BLOCK fb_HAButton
  VAR_INPUT
    in        : bool;               (* physical push-button digital input: TRUE = pressed *)
    pressTime : time := T#750ms;    (* hold duration separating short click from long press *)
    name      : string [48];        (* display name shown in HA *)
    area      : string [32] := '';  (* optional HA room / suggested_area, e.g. 'Hall' *)
    icon      : string [32] := '';  (* optional HA MDI icon, e.g. 'mdi:gesture-tap-button' *)
  END_VAR
  VAR_OUTPUT
    out      : bool;  (* raw copy of physical input *)
    click    : bool;  (* 1-scan TRUE pulse on short physical click OR HA apiClick *)
    press    : bool;  (* TRUE while held > pressTime OR 1-scan pulse on HA apiPress *)
    clickCnt : usint; (* wrapping 0..255 short-click counter *)
    pressCnt : usint; (* wrapping 0..255 long-press counter *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName     {PUBLIC_API} : string [48];             (* [R] button display name *)
    apiType     {PUBLIC_API} : string [16] := 'event';  (* [R] HA platform type *)
    apiClass    {PUBLIC_API} : string [16] := 'button'; (* [R] HA EventDeviceClass *)
    apiArea     {PUBLIC_API} : string [32];             (* [R] optional HA room / suggested_area *)
    apiIcon     {PUBLIC_API} : string [32];             (* [R] optional custom MDI icon *)

    apiClick    {PUBLIC_API} : bool;  (* [Pulse W] virtual short click triggered from HA *)
    apiPress    {PUBLIC_API} : bool;  (* [Pulse W] virtual long press triggered from HA *)

    apiClickCnt {PUBLIC_API} : usint; (* [R] wrap-safe counter polled by HA for click events *)
    apiPressCnt {PUBLIC_API} : usint; (* [R] wrap-safe counter polled by HA for press events *)

    internalButton  : fb_Button1;
    internaliButton : fb_iButton;
  END_VAR
  VAR_TEMP
  END_VAR

  internalButton.in := in;
  internalButton.pressTime := pressTime;
  internalButton();

  out := internalButton.out;
  click := internalButton.click OR apiClick;
  press := internalButton.press OR apiPress;

  internaliButton.click := click;
  internaliButton.press := press;
  internaliButton.name := name;
  internaliButton();

  clickCnt := internaliButton.clickCnt;
  pressCnt := internaliButton.pressCnt;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiClickCnt := clickCnt;
  apiPressCnt := pressCnt;

  (* Reset virtual trigger pulses at end of scan *)
  apiClick := false;
  apiPress := false;

END_FUNCTION_BLOCK
