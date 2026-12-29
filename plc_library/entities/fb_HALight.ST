(* Switched lighting controller wrapping Tecomat fb_iLight for TecoApi / Home Assistant.
   - Supports physical 1-button toggle or 2-button on/off + central lightReset.
   - Shadow-Copy RETAIN apiTimeLimitSec exposes an editable auto-off timer in HA.
   - HA entities unlocked: light + Auto-off timer config number. *)

FUNCTION_BLOCK fb_HALight
  VAR_INPUT
    lightOn        : bool R_EDGE;      (* rising edge turns light ON *)
    lightOff       : bool R_EDGE;      (* rising edge turns light OFF *)
    lightToggle    : bool R_EDGE;      (* rising edge toggles light state *)
    timeLimit      : time := T#0s;     (* default auto-off limit; T#0s disables timer, max 65535s *)
    webToggle      : bool R_EDGE;      (* rising edge toggle from PLC WebMaker page *)
    lightReset     : bool R_EDGE;      (* central lights-off rising edge *)
    name           : string [48];      (* display name shown in HA and iFoxtrot *)
    area           : string [32] := ''; (* optional HA room / suggested_area *)
    icon           : string [32] := ''; (* optional HA MDI icon, e.g. 'mdi:ceiling-light' *)
  END_VAR
  VAR_OUTPUT
    out            : bool;             (* lamp relay output: TRUE = ON; wire to DO *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName         {PUBLIC_API} : string [48];           (* [R] display name *)
    apiType         {PUBLIC_API} : string [16] := 'light'; (* [R] HA platform type *)
    apiClass        {PUBLIC_API} : string [16] := 'onoff'; (* [R] HA light class *)
    apiArea         {PUBLIC_API} : string [32];           (* [R] HA suggested_area *)
    apiIcon         {PUBLIC_API} : string [32];           (* [R] custom MDI icon *)

    apiLightOn      {PUBLIC_API} : bool; (* [Pulse W] HA light.turn_on command *)
    apiLightOff     {PUBLIC_API} : bool; (* [Pulse W] HA light.turn_off command *)
    apiLightToggle  {PUBLIC_API} : bool; (* [Pulse W] toggle command *)
    apiLightReset   {PUBLIC_API} : bool; (* [Pulse W] central-off command *)
    apiTimeLimitSec {PUBLIC_API} : uint; (* [R/W Shadow-Copy] auto-off timer [s], 0 = disabled *)
    apiOut          {PUBLIC_API} : bool; (* [R] live light state *)

    internalLight     : fb_iLight;
    _prevApiLimitSec  : uint;
    _bootSynced       : bool := false;
    _effectiveLimit   : time;
  END_VAR
  VAR RETAIN
    _timeLimitSec     : uint := 0;
    _prevInLimitSec   : uint := 0;
    _hasRetainedLimit : bool := false;
  END_VAR
  VAR_TEMP
    _rawSec     : udint;
    _inLimitSec : uint;
  END_VAR

  _rawSec := TIME_TO_UDINT(timeLimit) / 1000;
  IF _rawSec > 65535 THEN
    _inLimitSec := 65535;
  ELSE
    _inLimitSec := UDINT_TO_UINT(_rawSec);
  END_IF;

  IF NOT _hasRetainedLimit THEN
    _timeLimitSec := _inLimitSec;
    _prevInLimitSec := _inLimitSec;
    _hasRetainedLimit := true;
  END_IF;

  IF NOT _bootSynced THEN
    apiTimeLimitSec := _timeLimitSec;
    _prevApiLimitSec := _timeLimitSec;
    _bootSynced := true;
  END_IF;

  IF apiTimeLimitSec <> _prevApiLimitSec THEN
    _timeLimitSec := apiTimeLimitSec;
  ELSIF _inLimitSec <> _prevInLimitSec THEN
    _timeLimitSec := _inLimitSec;
  END_IF;

  _effectiveLimit := UDINT_TO_TIME(UINT_TO_UDINT(_timeLimitSec) * 1000);

  internalLight.lightOn := lightOn OR apiLightOn;
  internalLight.lightOff := lightOff OR apiLightOff;
  internalLight.lightToggle := lightToggle OR apiLightToggle;
  internalLight.webToggle := webToggle;
  internalLight.lightReset := lightReset OR apiLightReset;
  internalLight.timeLimit := _effectiveLimit;
  internalLight.name := name;

  internalLight();

  out := internalLight.out;

  apiName := name;
  apiArea := area;
  apiIcon := icon;
  apiOut := out;

  apiTimeLimitSec := _timeLimitSec;
  _prevApiLimitSec := _timeLimitSec;
  _prevInLimitSec := _inLimitSec;

  apiLightOn := false;
  apiLightOff := false;
  apiLightToggle := false;
  apiLightReset := false;

END_FUNCTION_BLOCK
