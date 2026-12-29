(* General-purpose relay wrapper over Tecomat fb_iRelay for sockets, pumps,
   irrigation zones, or outdoor lights (set entityType := 'light').
   - PLC-managed timed pulse auto-stops inside PLC even if HA is offline.
   - HA entities unlocked: switch (or light) + Pulse duration number + Run timed pulse button. *)

FUNCTION_BLOCK fb_HARelay
  VAR_INPUT
    in              : bool;                  (* direct level override: out := internalRelay.out OR in *)
    relayOn         : bool R_EDGE;           (* rising edge turns relay ON *)
    relayOff        : bool R_EDGE;           (* rising edge turns relay OFF and cancels active pulse *)
    relayToggle     : bool R_EDGE;           (* rising edge toggles relay state *)
    pulseTime       : time := T#0s;          (* default timed pulse duration; T#0s = disabled, max 65535s *)
    webToggle       : bool R_EDGE;           (* rising edge toggle from WebMaker page *)
    relayReset      : bool R_EDGE;           (* central-off rising edge; cancels active pulse *)
    symbol          : uint;                  (* optional iFoxtrot icon code passed to fb_iRelay *)
    name            : string [48];           (* display name shown in HA *)
    entityType      : string [16] := 'switch'; (* HA platform: 'switch' or 'light' (e.g. outdoor lights) *)
    class           : string [16] := 'switch'; (* HA device_class: 'switch', 'outlet', or 'onoff' *)
    area            : string [32] := '';     (* optional HA room / suggested_area, e.g. 'Garden' *)
    icon            : string [32] := '';     (* optional HA MDI icon, e.g. 'mdi:sprinkler' *)
    autoOffOnManual : bool := true;          (* TRUE: relayOn / apiRelayOn also auto-stop after pulseTime > 0 *)
  END_VAR
  VAR_OUTPUT
    out             : bool;                  (* relay output: TRUE = energized; wire to DO *)
    out_on          : bool;                  (* 1-scan rising-edge pulse when output turns ON *)
    out_off         : bool;                  (* 1-scan pulse when internalRelay.out turns OFF *)
    fbPtr           : udint;                 (* internal fb_iRelay pointer *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName         {PUBLIC_API} : string [48];            (* [R] display name *)
    apiType         {PUBLIC_API} : string [16] := 'switch'; (* [R] copied from entityType *)
    apiClass        {PUBLIC_API} : string [16] := 'switch'; (* [R] copied from class *)
    apiArea         {PUBLIC_API} : string [32];            (* [R] HA suggested_area *)
    apiIcon         {PUBLIC_API} : string [32];            (* [R] custom MDI icon *)

    apiRelayOn      {PUBLIC_API} : bool; (* [Pulse W] HA turn_on command *)
    apiRelayOff     {PUBLIC_API} : bool; (* [Pulse W] HA turn_off command *)
    apiRelayToggle  {PUBLIC_API} : bool; (* [Pulse W] toggle command *)
    apiRelayReset   {PUBLIC_API} : bool; (* [Pulse W] central-off command *)
    apiTriggerPulse {PUBLIC_API} : bool; (* [Pulse W] HA Run timed pulse button; resets timer on re-trigger *)
    apiPulseTimeSec {PUBLIC_API} : uint; (* [R/W Shadow-Copy] timed pulse duration [s], 0..65535 *)

    apiOut          {PUBLIC_API} : bool; (* [R] live relay state *)

    internalRelay     : fb_iRelay;
    _prevApiPulseSec  : uint;
    _prevIn           : bool := false;
    _bootSynced       : bool := false;
    _pulseActive      : bool := false;
    _pulseTimer       : TON;
  END_VAR
  VAR RETAIN
    _pulseTimeSec     : uint := 0;
    _prevInPulseSec   : uint := 0;
    _hasRetainedPulse : bool := false;
  END_VAR
  VAR_TEMP
    _autoOff    : bool;
    _triggerNow : bool;
    _startPulse : bool;
    _inEdge     : bool;
    _rawSec     : udint;
    _inPulseSec : uint;
  END_VAR

  _rawSec := TIME_TO_UDINT(pulseTime) / 1000;
  IF _rawSec > 65535 THEN
    _inPulseSec := 65535;
  ELSE
    _inPulseSec := UDINT_TO_UINT(_rawSec);
  END_IF;

  IF NOT _hasRetainedPulse THEN
    _pulseTimeSec := _inPulseSec;
    _prevInPulseSec := _inPulseSec;
    _hasRetainedPulse := true;
  END_IF;

  IF NOT _bootSynced THEN
    apiPulseTimeSec := _pulseTimeSec;
    _prevApiPulseSec := _pulseTimeSec;
    _bootSynced := true;
  END_IF;

  IF apiPulseTimeSec <> _prevApiPulseSec THEN
    _pulseTimeSec := apiPulseTimeSec;
  ELSIF _inPulseSec <> _prevInPulseSec THEN
    _pulseTimeSec := _inPulseSec;
  END_IF;

  _triggerNow := apiTriggerPulse AND (_pulseTimeSec > 0);
  _startPulse := (_pulseTimeSec > 0) AND (
    _triggerNow
    OR (autoOffOnManual AND (
      relayOn
      OR apiRelayOn
      OR ((NOT internalRelay.out) AND (relayToggle OR apiRelayToggle OR webToggle))
    ))
  );

  (* Safe PLC-managed timed pulse (re-triggering resets TON elapsed time cleanly) *)
  IF _startPulse THEN
    _pulseActive := true;
  END_IF;
  IF relayOff OR apiRelayOff OR relayReset OR apiRelayReset THEN
    _pulseActive := false;
  END_IF;

  _pulseTimer(
    IN := _pulseActive AND (NOT _startPulse),
    PT := UDINT_TO_TIME(UINT_TO_UDINT(_pulseTimeSec) * 1000)
  );
  _autoOff := false;
  IF _pulseActive AND _pulseTimer.Q THEN
    _pulseActive := false;
    _autoOff := true;
  END_IF;

  internalRelay.relayOn := relayOn OR apiRelayOn OR _triggerNow;
  internalRelay.relayOff := relayOff OR apiRelayOff OR _autoOff;
  internalRelay.relayToggle := relayToggle OR apiRelayToggle;
  internalRelay.webToggle := webToggle;
  internalRelay.relayReset := relayReset OR apiRelayReset;
  internalRelay.pulseTime := T#0s;
  internalRelay.symbol := symbol;
  internalRelay.name := name;

  internalRelay();

  (* Cancel timer cleanly if relay was switched off via toggle *)
  IF _pulseActive AND (NOT internalRelay.out) AND (NOT _startPulse) THEN
    _pulseActive := false;
  END_IF;

  _inEdge := in AND (NOT _prevIn);
  _prevIn := in;

  out := internalRelay.out OR in;
  out_on := internalRelay.out_on OR _inEdge;
  out_off := internalRelay.out_off;
  fbPtr := internalRelay.fbPtr;

  apiName := name;
  apiType := entityType;
  apiClass := class;
  apiArea := area;
  apiIcon := icon;
  apiOut := out;

  apiPulseTimeSec := _pulseTimeSec;
  _prevApiPulseSec := _pulseTimeSec;
  _prevInPulseSec := _inPulseSec;

  apiRelayOn := false;
  apiRelayOff := false;
  apiRelayToggle := false;
  apiRelayReset := false;
  apiTriggerPulse := false;

END_FUNCTION_BLOCK
