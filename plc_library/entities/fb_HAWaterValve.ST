(* Motorized 2-way water shutoff valve wrapper over fb_iJalousie for TecoApi / HA.
   - Supports OPEN, CLOSE, and mid-travel STOP (ValveEntityFeature.STOP).
   - HA entities unlocked: water valve with position, is_opening, is_closing, is_closed. *)

FUNCTION_BLOCK fb_HAWaterValve
  VAR_INPUT
    open          : bool R_EDGE;      (* rising edge opens valve *)
    close         : bool R_EDGE;      (* rising edge closes valve *)
    openCloseTime : time := T#10s;    (* full actuator open/close travel duration *)
    name          : string [48];      (* display name shown in HA *)
    stop          : bool R_EDGE;      (* rising edge stops valve mid-travel *)
    area          : string [32] := ''; (* optional HA room / suggested_area *)
    icon          : string [32] := ''; (* optional HA MDI icon *)
  END_VAR
  VAR_OUTPUT
    outOpen       : bool;  (* actuator OPEN relay output; wire to DO *)
    outClose      : bool;  (* actuator CLOSE relay output; wire to DO *)
    sig           : bool;  (* TRUE while actuator is running *)
    sigOpen       : bool;  (* TRUE when fully open *)
    sigClose      : bool;  (* TRUE when fully closed *)
    posit         : usint; (* estimated position: 0 = fully open .. 100 = fully closed *)
    fbPtr         : udint; (* internal fb_iJalousie pointer *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName          {PUBLIC_API} : string [48];           (* [R] display name *)
    apiType          {PUBLIC_API} : string [16] := 'valve'; (* [R] HA platform type *)
    apiClass         {PUBLIC_API} : string [16] := 'water'; (* [R] water shutoff valve class *)
    apiArea          {PUBLIC_API} : string [32];           (* [R] HA suggested_area *)
    apiIcon          {PUBLIC_API} : string [32];           (* [R] custom MDI icon *)

    apiOpen          {PUBLIC_API} : bool;  (* [Pulse W] HA open_valve command *)
    apiClose         {PUBLIC_API} : bool;  (* [Pulse W] HA close_valve command *)
    apiStop          {PUBLIC_API} : bool;  (* [Pulse W] HA stop_valve command *)

    apiOutOpen       {PUBLIC_API} : bool;  (* [R] HA is_opening *)
    apiOutClose      {PUBLIC_API} : bool;  (* [R] HA is_closing *)
    apiSig           {PUBLIC_API} : bool;  (* [R] running attribute *)
    apiSigOpen       {PUBLIC_API} : bool;  (* [R] fully open limit flag *)
    apiSigClose      {PUBLIC_API} : bool;  (* [R] fully closed limit flag *)
    apiPosit         {PUBLIC_API} : usint; (* [R] HA current_valve_position *)
    apiOpenCloseTime {PUBLIC_API} : time;  (* [R] travel duration attribute *)

    internalValve : fb_iJalousie;
  END_VAR
  VAR_TEMP
  END_VAR

  internalValve.up := open OR apiOpen;
  internalValve.dw := close OR apiClose;
  internalValve.stop := stop OR apiStop;

  internalValve.upDwTime := openCloseTime;
  internalValve.rotTime := openCloseTime;
  internalValve.pauseTime := T#1.0s;
  internalValve.ctrTime := T#1.0s;
  internalValve.name := name;

  internalValve();

  outOpen := internalValve.outUp;
  apiOutOpen := outOpen;
  outClose := internalValve.outDw;
  apiOutClose := outClose;
  sig := internalValve.sig;
  apiSig := sig;
  sigOpen := internalValve.sigUp;
  apiSigOpen := sigOpen;
  sigClose := internalValve.sigDw;
  apiSigClose := sigClose;
  posit := internalValve.posit;
  apiPosit := posit;
  apiOpenCloseTime := openCloseTime;
  fbPtr := internalValve.fbPtr;

  apiName := name;
  apiArea := area;
  apiIcon := icon;

  apiOpen := false;
  apiClose := false;
  apiStop := false;

END_FUNCTION_BLOCK
