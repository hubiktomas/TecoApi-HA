(* Universal Central Equitherm Heat-Pump Heating Manager (up to 16 hydraulic zones).
   Unused zone slots simply leave zoneArea[i] := 0.0.

   Prevents heat-pump short-cycling and preserves COP by guaranteeing a configurable
   minimum open floor area whenever heating is active:
   - Active demand (`activeZonesCount > 0`):
       Ensures >= `minOpenAreaPct` (default 35%) of weighted floor area stays open
       using 3-stage deficit-weighted distribution with Schmitt-trigger hysteresis
       (+3.0% release, +1.5% latched fill) and an output deadband/rate limiter so
       bypass-boosted actuators stay calm for variable-speed dT pumps and respect
       manual HA valve overrides:
         Stage 1: Priority 3 (e.g. Bathrooms, Toilets, Towel Radiators)
         Stage 2: Priority 2 (e.g. Living areas, Kids rooms, Study)
         Stage 3: Priority 1 (Normal rooms)
         Priority 0: Strictly excluded from bypass (always stay cold/unboosted)
   - Idle (`activeZonesCount = 0`, e.g. sunny afternoon):
       Maintains optional `defaultIdleOpenPct` (default 10%, Stage 1 / Priority 3 only)
       to smoothly absorb post-run heat without overheating living spaces. Set to 0.0
       if you have an external hydraulic bypass and prefer 100% closed valves when idle.
   - Optional `heatDemandOut` boolean output for an external heat-pump demand contact.
   - Summer/Winter master toggle (`apiHeatingSeason`) + rising-edge weekly valve exercise. *)

FUNCTION_BLOCK fb_HAHeatingManager
  VAR_INPUT
    name               : string [48] := 'Heating Manager'; (* HA device display name *)
    area               : string [32] := 'Heating';         (* optional HA room / suggested_area *)
    defaultMinOpenPct  : real := 35.0;  (* min open floor area [%] when heating is active *)
    defaultIdleOpenPct : real := 10.0;  (* max P3 comfort flow [%] when 0 zones call for heat *)
    maxBypassOvershoot : real := 1.5;   (* max room overshoot [C] before stopping bypass into that room *)
    exerciseTrigger    : bool := false; (* rising-edge weekly pulse in summer to exercise valves *)
    exerciseDuration   : time := T#5m;  (* summer valve anti-seize run duration *)
    bypassDeadband     : real := 5.0;   (* min % output change during bypass before moving actuators *)
    minBypassUpdate    : time := T#3m;  (* min interval between small bypass re-balancing moves *)

    (* Per-zone inputs: index 1..16 (set zoneArea[i] := 0.0 for unused slots) *)
    zoneArea          : ARRAY [1..16] OF real;  (* heated floor area / flow weight [m2] *)
    zoneReqPos        : ARRAY [1..16] OF real;  (* requested opening from fb_HARoomHeating [0..100%] *)
    zoneMaxOpen       : ARRAY [1..16] OF real;  (* hydraulic balancing cap [0..100%] *)
    zoneDeficit       : ARRAY [1..16] OF real;  (* setTemp - roomTemp [C] *)
    zoneFloorOverTemp : ARRAY [1..16] OF bool;  (* TRUE = do not dump bypass heat into this floor *)
    zonePriority      : ARRAY [1..16] OF usint; (* 3 = 1st prio, 2 = 2nd prio, 1 = normal, 0 = NEVER bypass *)
    zoneActive        : ARRAY [1..16] OF bool;  (* heatingActive from fb_HARoomHeating *)
  END_VAR
  VAR_OUTPUT
    zoneOutPos        : ARRAY [1..16] OF real;  (* final valve command [0..100%] -> heating actuators *)
    heatingSeason     : bool;                   (* active winter/summer master state *)
    openAreaPct       : real;                   (* actual weighted open floor area [%] *)
    bypassActive      : bool;                   (* TRUE when anti-cycling bypass actually boosted valves *)
    activeZonesCount  : usint;                  (* count of zones actively calling for heat *)
    exerciseActive    : bool;                   (* TRUE during summer anti-seize valve exercise *)
    heatDemandOut     : bool;                   (* optional external demand contact for heat pump *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName           {PUBLIC_API} : string [48];                    (* [R] HA device display name *)
    apiType           {PUBLIC_API} : string [24] := 'heating_manager'; (* [R] HA platform type *)
    apiArea           {PUBLIC_API} : string [32];                    (* [R] HA suggested_area *)

    apiHeatingSeason  {PUBLIC_API} : bool;  (* [R/W Shadow-Copy] master Winter/Summer switch *)
    apiMinOpenAreaPct {PUBLIC_API} : real;  (* [R/W Shadow-Copy] min open floor area slider [0..80%] *)
    apiOpenAreaPct    {PUBLIC_API} : real;  (* [R] live weighted open floor area [%] *)
    apiBypassActive   {PUBLIC_API} : bool;  (* [R] live heat-pump bypass indicator *)
    apiActiveZones    {PUBLIC_API} : usint; (* [R] live count of zones calling for heat *)
    apiExerciseActive {PUBLIC_API} : bool;  (* [R] live summer valve exercise indicator *)

    _prevApiSeason    : bool;
    _prevApiMinOpen   : real;
    _bootSynced       : bool := false;
    _bypassLatched    : bool := false;
    _exerciseRunning  : bool := false;
    _prevExerciseTrig : bool := false;
    _exerciseTimer    : TON;
    _lastOutPos       : ARRAY [1..16] OF real;
    _lastRawReq       : ARRAY [1..16] OF real;
    _outInitialized   : bool := false;
    _outHoldTimer     : TON;
  END_VAR
  VAR RETAIN
    _heatingSeason    : bool := true;
    _minOpenAreaPct   : real := 35.0;
    _prevInMinOpen    : real := 35.0;
    _hasRetained      : bool := false;
  END_VAR
  VAR_TEMP
    i                 : int;
    stage             : int;
    maxStage          : int;
    pass              : int;
    _candPos          : ARRAY [1..16] OF real;
    _totalArea        : real;
    _rawOpenArea      : real;
    _openArea         : real;
    _openAreaBefore   : real;
    _effTargetPct     : real;
    _targetOpenArea   : real;
    _fillOpenArea     : real;
    _releaseOpenArea  : real;
    _deficitArea      : real;
    _remToFill        : real;
    _weightedCapSum   : real;
    _score            : real;
    _remPct           : real;
    _zoneWeight       : real;
    _addArea          : real;
    _addPos           : real;
    _actualAddPos     : real;
    _capPos           : real;
    _eligible         : bool;
    _exerciseEdge     : bool;
    _urgentOut        : bool;
    _timerUpdated     : bool;
    _actCnt           : usint;
  END_VAR

  (* 1. Cold start & restart synchronization *)
  IF NOT _hasRetained THEN
    _heatingSeason := true;
    _minOpenAreaPct := MAX(MIN(defaultMinOpenPct, 80.0), 0.0);
    _prevInMinOpen := defaultMinOpenPct;
    _hasRetained := true;
  END_IF;

  IF NOT _bootSynced THEN
    _minOpenAreaPct := MAX(MIN(_minOpenAreaPct, 80.0), 0.0);
    apiHeatingSeason := _heatingSeason;
    apiMinOpenAreaPct := _minOpenAreaPct;
    _prevApiSeason := _heatingSeason;
    _prevApiMinOpen := _minOpenAreaPct;
    _bootSynced := true;
  END_IF;

  (* 2. Shadow-Copy API & input updates (only advance _prevInMinOpen when accepted!) *)
  IF apiHeatingSeason <> _prevApiSeason THEN
    _heatingSeason := apiHeatingSeason;
  END_IF;

  IF ABS(apiMinOpenAreaPct - _prevApiMinOpen) > 0.1 THEN
    _minOpenAreaPct := MAX(MIN(apiMinOpenAreaPct, 80.0), 0.0);
  ELSIF ABS(defaultMinOpenPct - _prevInMinOpen) > 0.1 THEN
    _minOpenAreaPct := MAX(MIN(defaultMinOpenPct, 80.0), 0.0);
    _prevInMinOpen := defaultMinOpenPct;
  END_IF;

  (* 3. Summer weekly anti-seize valve exercise (rising-edge triggered) *)
  _exerciseEdge := exerciseTrigger AND (NOT _prevExerciseTrig);
  _prevExerciseTrig := exerciseTrigger;

  IF (NOT _heatingSeason) AND _exerciseEdge THEN
    _exerciseRunning := true;
  END_IF;
  IF _heatingSeason THEN
    _exerciseRunning := false;
  END_IF;
  _exerciseTimer(IN := _exerciseRunning, PT := exerciseDuration);
  IF _exerciseRunning AND _exerciseTimer.Q THEN
    _exerciseRunning := false;
  END_IF;

  (* 4. Seed candidate positions from individual room requests & compute raw open area *)
  _totalArea := 0.0;
  _rawOpenArea := 0.0;
  _actCnt := 0;

  FOR i := 1 TO 16 DO
    IF zoneArea[i] > 0.0 THEN
      IF _exerciseRunning THEN
        _candPos[i] := 100.0;
      ELSE
        _candPos[i] := MAX(MIN(zoneReqPos[i], zoneMaxOpen[i]), 0.0);
      END_IF;

      _totalArea := _totalArea + zoneArea[i];
      _rawOpenArea := _rawOpenArea + (zoneArea[i] * _candPos[i] / 100.0);

      IF zoneActive[i] THEN
        _actCnt := _actCnt + 1;
      END_IF;
    ELSE
      _candPos[i] := 0.0;
    END_IF;
  END_FOR;

  (* 5. Heat-pump anti-cycling minimum open floor area guarantee with real Schmitt hysteresis
        - Latches ON when raw open area < _effTargetPct
        - Fills smoothly to _effTargetPct + 1.5% while latched (preventing boundary chatter)
        - Releases OFF when raw open area >= _effTargetPct + 3.0% *)
  _openArea := _rawOpenArea;
  bypassActive := false;
  IF (_heatingSeason OR (_actCnt > 0)) AND (NOT _exerciseRunning) AND (_totalArea > 0.0) THEN
    IF _actCnt > 0 THEN
      _effTargetPct := _minOpenAreaPct;
      maxStage := 3;
    ELSE
      _effTargetPct := MIN(MAX(defaultIdleOpenPct, 0.0), _minOpenAreaPct);
      maxStage := 1;
    END_IF;

    IF _effTargetPct > 0.0 THEN
      _targetOpenArea := _totalArea * (_effTargetPct / 100.0);
      _fillOpenArea := _totalArea * (MIN(_effTargetPct + 1.5, 100.0) / 100.0);
      _releaseOpenArea := _totalArea * (MIN(_effTargetPct + 3.0, 100.0) / 100.0);

      IF _rawOpenArea < _targetOpenArea THEN
        _bypassLatched := true;
      ELSIF _rawOpenArea >= _releaseOpenArea THEN
        _bypassLatched := false;
      END_IF;

      IF _bypassLatched AND (_openArea < _fillOpenArea) THEN
        _openAreaBefore := _openArea;

        FOR stage := 1 TO maxStage DO
          FOR pass := 1 TO 2 DO
            _deficitArea := _fillOpenArea - _openArea;
            IF _deficitArea <= 0.05 THEN
              EXIT;
            END_IF;

            _weightedCapSum := 0.0;
            FOR i := 1 TO 16 DO
              _capPos := MAX(MIN(zoneMaxOpen[i], 100.0), 0.0);
              _remPct := _capPos - _candPos[i];
              _eligible := (zoneArea[i] > 0.0)
                AND (NOT zoneFloorOverTemp[i])
                AND (_remPct > 0.5)
                AND (zoneDeficit[i] > -maxBypassOvershoot);

              IF _eligible THEN
                IF stage = 1 THEN
                  _eligible := (zonePriority[i] >= 3);
                ELSIF stage = 2 THEN
                  _eligible := (zonePriority[i] >= 2);
                ELSE
                  _eligible := (zonePriority[i] >= 1);
                END_IF;
              END_IF;

              IF _eligible THEN
                _score := MAX(zoneDeficit[i] + maxBypassOvershoot, 0.1);
                _weightedCapSum := _weightedCapSum + (zoneArea[i] * (_remPct / 100.0) * _score);
              END_IF;
            END_FOR;

            IF _weightedCapSum <= 0.01 THEN
              EXIT;
            END_IF;

            _remToFill := _deficitArea;
            FOR i := 1 TO 16 DO
              IF _remToFill <= 0.05 THEN
                EXIT;
              END_IF;

              _capPos := MAX(MIN(zoneMaxOpen[i], 100.0), 0.0);
              _remPct := _capPos - _candPos[i];
              _eligible := (zoneArea[i] > 0.0)
                AND (NOT zoneFloorOverTemp[i])
                AND (_remPct > 0.5)
                AND (zoneDeficit[i] > -maxBypassOvershoot);

              IF _eligible THEN
                IF stage = 1 THEN
                  _eligible := (zonePriority[i] >= 3);
                ELSIF stage = 2 THEN
                  _eligible := (zonePriority[i] >= 2);
                ELSE
                  _eligible := (zonePriority[i] >= 1);
                END_IF;
              END_IF;

              IF _eligible THEN
                _score := MAX(zoneDeficit[i] + maxBypassOvershoot, 0.1);
                _zoneWeight := zoneArea[i] * (_remPct / 100.0) * _score;
                _addArea := _deficitArea * (_zoneWeight / _weightedCapSum);
                _addPos := (_addArea / zoneArea[i]) * 100.0;

                (* Avoid hairline valve cracks (<15%) without overshooting across multiple zones *)
                IF (_candPos[i] < 1.0) AND (_addPos > 0.5) AND (_addPos < 15.0) THEN
                  _addPos := MIN(15.0, _capPos);
                END_IF;

                _actualAddPos := MIN(_candPos[i] + _addPos, _capPos) - _candPos[i];
                _candPos[i] := _candPos[i] + _actualAddPos;
                _remToFill := _remToFill - (zoneArea[i] * _actualAddPos / 100.0);
              END_IF;
            END_FOR;

            _openArea := 0.0;
            FOR i := 1 TO 16 DO
              IF zoneArea[i] > 0.0 THEN
                _openArea := _openArea + (zoneArea[i] * _candPos[i] / 100.0);
              END_IF;
            END_FOR;
          END_FOR;

          IF (_fillOpenArea - _openArea) <= 0.05 THEN
            EXIT;
          END_IF;
        END_FOR;

        bypassActive := (_openArea > (_openAreaBefore + 0.05));
      END_IF;
    ELSE
      _bypassLatched := false;
    END_IF;
  ELSE
    _bypassLatched := false;
  END_IF;

  (* 6. Output deadband & rate limiter: keeps bypass-boosted valves calm for dT pumps
        and prevents 0.01 C temperature noise from overwriting manual HA valve moves *)
  _outHoldTimer(IN := _outInitialized, PT := minBypassUpdate);
  _timerUpdated := false;

  FOR i := 1 TO 16 DO
    IF zoneArea[i] > 0.0 THEN
      _urgentOut := (NOT _outInitialized)
        OR _exerciseRunning
        OR ((_candPos[i] <= 0.01) AND (_lastOutPos[i] > 0.01))
        OR ((_candPos[i] > 0.01) AND (_lastOutPos[i] <= 0.01))
        OR (ABS(zoneReqPos[i] - _lastRawReq[i]) >= 0.5);

      IF _urgentOut THEN
        _lastOutPos[i] := _candPos[i];
      ELSIF _outHoldTimer.Q AND (ABS(_candPos[i] - _lastOutPos[i]) >= bypassDeadband) THEN
        _lastOutPos[i] := _candPos[i];
        _timerUpdated := true;
      END_IF;

      zoneOutPos[i] := _lastOutPos[i];
      _lastRawReq[i] := zoneReqPos[i];
    ELSE
      _lastOutPos[i] := 0.0;
      _lastRawReq[i] := 0.0;
      zoneOutPos[i] := 0.0;
    END_IF;
  END_FOR;

  _outInitialized := true;
  IF _timerUpdated THEN
    _outHoldTimer(IN := false, PT := minBypassUpdate);
  END_IF;

  (* Recompute published open area & bypass state from actual emitted zoneOutPos *)
  _openArea := 0.0;
  FOR i := 1 TO 16 DO
    IF zoneArea[i] > 0.0 THEN
      _openArea := _openArea + (zoneArea[i] * zoneOutPos[i] / 100.0);
    END_IF;
  END_FOR;
  bypassActive := _bypassLatched AND (_openArea > (_rawOpenArea + 0.05));

  (* 7. Publish outputs & API status *)
  heatingSeason := _heatingSeason;
  IF _totalArea > 0.0 THEN
    openAreaPct := (_openArea / _totalArea) * 100.0;
  ELSE
    openAreaPct := 0.0;
  END_IF;
  activeZonesCount := _actCnt;
  exerciseActive := _exerciseRunning;
  (* Always call heat pump when any zone actively calls for heat, including summer frost protection *)
  heatDemandOut := (_actCnt > 0);

  apiName := name;
  apiArea := area;
  apiHeatingSeason := _heatingSeason;
  apiMinOpenAreaPct := _minOpenAreaPct;
  apiOpenAreaPct := openAreaPct;
  apiBypassActive := bypassActive;
  apiActiveZones := activeZonesCount;
  apiExerciseActive := exerciseActive;

  _prevApiSeason := _heatingSeason;
  _prevApiMinOpen := _minOpenAreaPct;

END_FUNCTION_BLOCK
