(* Universal blind / shutter / window / awning wrapper over fb_iJalousie for TecoApi / HA.
   - Lean {PUBLIC_API} footprint (15 vars): omits redundant internal diagnostic flags
     (apiCtrUp/Dw, apiSig/Up/Dw, apiPd, apiUpDwTime) while keeping all PLC VAR_OUTPUTs intact.
   - Supports closed-loop position slider (apiSetPosition) including safe mid-travel
     target updates and direction reversals without accidentally stopping fb_iJalousie.
   - Optional asymmetric slat step timings (rotTimeUp / rotTimeDw); defaults to rotTime.
   - Wire physical wall switches using fb_HALocalButton so blind buttons don't bloat TecoApi.pub. *)

FUNCTION_BLOCK fb_HAJalousie
  VAR_INPUT
    rotUp     : bool R_EDGE;            (* step slats up (short click UP) *)
    up        : bool R_EDGE;            (* run fully up (long press UP) *)
    rotDw     : bool R_EDGE;            (* step slats down (short click DOWN) *)
    dw        : bool R_EDGE;            (* run fully down (long press DOWN) *)
    block     : bool;                   (* external hardware/wind/rain block: TRUE blocks motion *)
    stop      : bool R_EDGE;            (* stop active movement *)
    ctrUp     : bool R_EDGE;            (* central UP command, delayed by ctrTime *)
    ctrDw     : bool R_EDGE;            (* central DOWN command, delayed by ctrTime *)
    webUp     : bool R_EDGE;            (* WebMaker UP command *)
    webDw     : bool R_EDGE;            (* WebMaker DOWN command *)
    upDwTime  : time := T#70s;          (* full top-to-bottom travel time for position estimation *)
    rotTime   : time := T#0.5s;         (* default slat tilt step duration *)
    pauseTime : time := T#1.0s;         (* motor direction-reversal dead time *)
    ctrTime   : time := T#1.0s;         (* staggered start delay for central commands *)
    name      : string [48];            (* display name shown in HA *)
    class     : string [16] := 'blind'; (* HA device_class: 'blind', 'window', 'awning', 'shutter' *)
    area      : string [32] := '';      (* optional HA room / suggested_area *)
    icon      : string [32] := '';      (* optional HA MDI icon *)
    rotTimeUp : time := T#0s;           (* optional UP slat step override; T#0s = use rotTime *)
    rotTimeDw : time := T#0s;           (* optional DOWN slat step override; T#0s = use rotTime *)
  END_VAR
  VAR_OUTPUT
    outUp     : bool;  (* motor UP relay output; wire to UP DO *)
    outDw     : bool;  (* motor DOWN relay output; wire to DOWN DO *)
    sig       : bool;  (* TRUE while motor is moving *)
    sigUp     : bool;  (* TRUE after reaching upper end-stop *)
    sigDw     : bool;  (* TRUE after reaching lower end-stop *)
    pd        : usint; (* internal tilt step state from fb_iJalousie *)
    posit     : usint; (* estimated position: 0 = fully up/open .. 100 = fully down/closed *)
    fbPtr     : udint; (* internal fb_iJalousie pointer *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName         {PUBLIC_API} : string [48];           (* [R] display name *)
    apiType         {PUBLIC_API} : string [16] := 'cover'; (* [R] HA platform type *)
    apiClass        {PUBLIC_API} : string [16] := 'blind'; (* [R] HA CoverDeviceClass *)
    apiArea         {PUBLIC_API} : string [32];           (* [R] HA suggested_area *)
    apiIcon         {PUBLIC_API} : string [32];           (* [R] custom MDI icon *)

    apiRotUp        {PUBLIC_API} : bool;  (* [Pulse W] HA open_cover_tilt *)
    apiUp           {PUBLIC_API} : bool;  (* [Pulse W] HA open_cover *)
    apiRotDw        {PUBLIC_API} : bool;  (* [Pulse W] HA close_cover_tilt *)
    apiDw           {PUBLIC_API} : bool;  (* [Pulse W] HA close_cover *)
    apiStop         {PUBLIC_API} : bool;  (* [Pulse W] HA stop_cover *)

    apiBlockLatched {PUBLIC_API} : bool;  (* [R/W Shadow-Copy] HA Block controls config switch *)
    apiSetPosition  {PUBLIC_API} : usint; (* [R/W Shadow-Copy] closed-loop target [0=up .. 100=down] *)

    apiOutUp        {PUBLIC_API} : bool;  (* [R] HA is_opening *)
    apiOutDw        {PUBLIC_API} : bool;  (* [R] HA is_closing *)
    apiPosit        {PUBLIC_API} : usint; (* [R] HA current_cover_position *)

    internalJalousie  : fb_iJalousie;
    _bootSynced       : bool := false;
    _prevApiBlock     : bool := false;
    _prevApiSetPos    : usint := 0;
    _posActive        : bool := false;
    _posPendingLaunch : bool := false; (* waiting for fb_iJalousie to stop before reversing *)
    _posTarget        : usint := 0;
    _posMovingUp      : bool := false;
    _posIdleWatchdog  : TON;
  END_VAR
  VAR RETAIN
    _blockLatched     : bool := false;
  END_VAR
  VAR_TEMP
    _cmdUp       : bool;
    _cmdDw       : bool;
    _cmdStop     : bool;
    _anyManual   : bool;
    _isBlocked   : bool;
    _clampedPos  : usint;
    _wantUp      : bool;
    _effRotTime  : time;
  END_VAR

  IF NOT _bootSynced THEN
    apiBlockLatched := _blockLatched;
    _prevApiBlock := _blockLatched;
    apiSetPosition := internalJalousie.posit;
    _prevApiSetPos := internalJalousie.posit;
    _bootSynced := true;
  END_IF;

  (* Shadow-Copy latched block control *)
  IF apiBlockLatched <> _prevApiBlock THEN
    _blockLatched := apiBlockLatched;
  END_IF;

  _isBlocked := block OR _blockLatched;
  _cmdUp := up OR apiUp;
  _cmdDw := dw OR apiDw;
  _cmdStop := stop OR apiStop;
  _anyManual := _cmdUp OR _cmdDw OR _cmdStop OR rotUp OR apiRotUp OR rotDw OR apiRotDw OR ctrUp OR ctrDw OR webUp OR webDw;

  (* Any manual command or active block cancels closed-loop positioning immediately *)
  IF _anyManual OR _isBlocked THEN
    _posActive := false;
    _posPendingLaunch := false;
  ELSIF apiSetPosition <> _prevApiSetPos THEN
    IF apiSetPosition > 100 THEN
      _clampedPos := 100;
    ELSE
      _clampedPos := apiSetPosition;
    END_IF;
    _posTarget := _clampedPos;

    IF _posTarget = internalJalousie.posit THEN
      (* Already at target: stop cleanly if currently moving *)
      _posActive := false;
      _posPendingLaunch := false;
      IF internalJalousie.sig THEN
        _cmdStop := true;
      END_IF;
    ELSE
      _wantUp := (_posTarget < internalJalousie.posit);
      _posMovingUp := _wantUp;
      _posActive := (_posTarget > 0) AND (_posTarget < 100);

      IF NOT internalJalousie.sig THEN
        (* Idle: start immediately in desired direction *)
        _posPendingLaunch := false;
        IF _wantUp THEN
          _cmdUp := true;
        ELSE
          _cmdDw := true;
        END_IF;
      ELSIF (_wantUp AND internalJalousie.outUp) OR ((NOT _wantUp) AND internalJalousie.outDw) THEN
        (* Already moving in the desired direction: DO NOT pulse up/dw (fb_iJalousie would stop!) *)
        _posPendingLaunch := false;
      ELSE
        (* Moving in opposite direction: stop first, then launch once sig drops to FALSE *)
        _cmdStop := true;
        _posPendingLaunch := true;
      END_IF;
    END_IF;
  END_IF;

  (* Complete deferred reverse launch as soon as drive comes to rest *)
  IF _posPendingLaunch AND (NOT internalJalousie.sig) AND (NOT _isBlocked) THEN
    _posPendingLaunch := false;
    IF _posMovingUp THEN
      _cmdUp := true;
    ELSE
      _cmdDw := true;
    END_IF;
  END_IF;

  (* Safety watchdog: if drive stays idle > pauseTime + 2s while positioning, abort cleanly *)
  _posIdleWatchdog(
    IN := (_posActive OR _posPendingLaunch) AND (NOT internalJalousie.sig) AND (NOT _cmdUp) AND (NOT _cmdDw),
    PT := pauseTime + T#2s
  );
  IF _posIdleWatchdog.Q THEN
    _posActive := false;
    _posPendingLaunch := false;
  END_IF;

  (* Stop automatically when target intermediate position is reached *)
  IF _posActive AND (NOT _posPendingLaunch) THEN
    IF _posMovingUp AND ((internalJalousie.posit <= _posTarget) OR internalJalousie.sigUp) THEN
      _posActive := false;
      _cmdStop := true;
    ELSIF (NOT _posMovingUp) AND ((internalJalousie.posit >= _posTarget) OR internalJalousie.sigDw) THEN
      _posActive := false;
      _cmdStop := true;
    END_IF;
  END_IF;

  internalJalousie.rotUp := rotUp OR apiRotUp;
  internalJalousie.up := _cmdUp;
  internalJalousie.rotDw := rotDw OR apiRotDw;
  internalJalousie.dw := _cmdDw;
  internalJalousie.block := _isBlocked;
  internalJalousie.stop := _cmdStop;
  internalJalousie.ctrUp := ctrUp;
  internalJalousie.ctrDw := ctrDw;
  internalJalousie.webUp := webUp;
  internalJalousie.webDw := webDw;

  _effRotTime := rotTime;
  IF (rotUp OR apiRotUp OR _cmdUp) AND (rotTimeUp > T#0s) THEN
    _effRotTime := rotTimeUp;
  ELSIF (rotDw OR apiRotDw OR _cmdDw) AND (rotTimeDw > T#0s) THEN
    _effRotTime := rotTimeDw;
  END_IF;

  internalJalousie.upDwTime := upDwTime;
  internalJalousie.rotTime := _effRotTime;
  internalJalousie.pauseTime := pauseTime;
  internalJalousie.ctrTime := ctrTime;
  internalJalousie.name := name;

  internalJalousie();

  outUp := internalJalousie.outUp;
  apiOutUp := outUp;
  outDw := internalJalousie.outDw;
  apiOutDw := outDw;
  sig := internalJalousie.sig;
  sigUp := internalJalousie.sigUp;
  sigDw := internalJalousie.sigDw;
  pd := internalJalousie.pd;
  posit := internalJalousie.posit;
  apiPosit := posit;
  fbPtr := internalJalousie.fbPtr;

  apiName := name;
  apiClass := class;
  apiArea := area;
  apiIcon := icon;

  apiBlockLatched := _blockLatched;
  _prevApiBlock := _blockLatched;

  IF (NOT _posActive) AND (NOT _posPendingLaunch) THEN
    apiSetPosition := posit;
    _prevApiSetPos := posit;
  ELSE
    _prevApiSetPos := apiSetPosition;
  END_IF;

  apiRotUp := false;
  apiUp := false;
  apiRotDw := false;
  apiDw := false;
  apiStop := false;

END_FUNCTION_BLOCK
