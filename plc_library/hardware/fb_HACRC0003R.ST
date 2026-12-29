(* Universal C-RC-0003R room thermostat & wall display wrapper for TecoApi / HA.
   - Bidirectional Shadow-Copy apiSetTemp & apiHvacMode (RETAIN across restarts)
   - Exposes room temperature, humidity, floor probe temperature, CO2 display input
   - Uses fb_HALocalButton internally for the 3 front-panel buttons so display
     navigation buttons do not waste {PUBLIC_API} budget (saves 21 vars per unit) *)

FUNCTION_BLOCK fb_HACRC0003R
  VAR_INPUT
    name          : string [48];          (* room display name; keep <= 30 chars for suffix headroom *)
    modulein      : TCIB_C_RC_0003R_IN;   (* CIB module input struct from IOConfigurator *)
    minTemp       : real := 15.0;         (* minimum allowed setpoint [C]; pushed to HA Climate *)
    maxTemp       : real := 35.0;         (* maximum allowed setpoint [C]; pushed to HA Climate *)
    area          : string [32] := '';    (* HA room / suggested_area; defaults to name if blank *)
    heatingActive : bool := false;        (* wire to fb_HARoomHeating.heatingActive for HA action *)
    editTimeout   : time := T#15s;        (* auto-exit wall setpoint edit mode after inactivity *)
  END_VAR
  VAR_OUTPUT
    moduleout      : TCIB_C_RC_0003R_OUT; (* CIB module display output struct *)
    setTempOut     : real;                (* active target room temperature [C] -> fb_HARoomHeating *)
    hvacEnabled    : bool;                (* TRUE = HEAT, FALSE = OFF -> fb_HARoomHeating *)
    roomTempOut    : real;                (* filtered room air temperature [C] *)
    floorTempOut   : real;                (* filtered external floor probe temperature [C] *)
    roomTempValid  : bool;                (* TRUE when internal temp sensor is valid (STAT.VLDT) *)
    floorTempValid : bool;                (* TRUE when external floor probe AI1 is valid (STAT.VLD1) *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    roomTemp     : fb_HASensorTemp;
    roomHumidity : fb_HASensorHumidity;
    roomCO2      : real;
    floorTemp    : fb_HASensorTemp;
    displayMode  : uint;
    tempEdit     : bool;
    prevPressTop : bool;
    prevPressMid : bool;
    prevPressBot : bool;

    (* Local non-API buttons for display navigation & setpoint editing *)
    buttonTop : fb_HALocalButton;
    buttonMid : fb_HALocalButton;
    buttonBot : fb_HALocalButton;

    apiName          {PUBLIC_API} : string [48]; (* [R] HA device display name *)
    apiArea          {PUBLIC_API} : string [32]; (* [R] HA suggested_area *)
    apiRoomCO2       {PUBLIC_API} : real;        (* [R/W] HA CO2 ppm value displayed on wall LCD *)
    apiSetTemp       {PUBLIC_API} : real;        (* [R/W Shadow-Copy] target room temperature [C] *)
    apiMinTemp       {PUBLIC_API} : real;        (* [R] HA Climate min_temp [C] *)
    apiMaxTemp       {PUBLIC_API} : real;        (* [R] HA Climate max_temp [C] *)
    apiHvacMode      {PUBLIC_API} : bool;        (* [R/W Shadow-Copy] TRUE = HEAT, FALSE = OFF *)
    apiHeatingActive {PUBLIC_API} : bool;        (* [R] HA Climate hvac_action heating/idle *)

    _prevApiSetTemp  : real;
    _prevApiHvacMode : bool;
    _bootSynced      : bool := false; (* resets to FALSE on every PLC restart *)
    _editTimer       : TON;
  END_VAR
  VAR_TEMP
    _effMin : real;
    _effMax : real;
  END_VAR
  VAR RETAIN
    setTemp     : real := 22.0;
    hvacOn      : bool := true;
  END_VAR

  _effMin := MIN(minTemp, maxTemp);
  _effMax := MAX(minTemp, maxTemp);

  (* 1. Sync non-retain API & shadow copies with RETAIN values after PLC restart *)
  IF NOT _bootSynced THEN
    setTemp := MAX(MIN(setTemp, _effMax), _effMin);
    apiSetTemp := setTemp;
    apiHvacMode := hvacOn;
    _prevApiSetTemp := setTemp;
    _prevApiHvacMode := hvacOn;
    _bootSynced := true;
  END_IF;

  (* 2. Detect external writes from Home Assistant / TecoApi *)
  IF ABS(apiSetTemp - _prevApiSetTemp) > 0.01 THEN
    setTemp := MAX(MIN(apiSetTemp, _effMax), _effMin);
  END_IF;
  IF apiHvacMode <> _prevApiHvacMode THEN
    hvacOn := apiHvacMode;
  END_IF;

  apiName := name;
  IF area <> '' THEN
    apiArea := area;
  ELSE
    apiArea := name;
  END_IF;
  apiMinTemp := _effMin;
  apiMaxTemp := _effMax;
  apiHeatingActive := heatingActive AND hvacOn;
  roomCO2 := apiRoomCO2;

  roomTemp(
    in := modulein.THERM,
    name := name + ' temperature'
  );
  roomHumidity(
    in := modulein.RH,
    name := name + ' humidity'
  );
  floorTemp(
    in := modulein.AI1,
    name := name + ' floor temperature'
  );

  buttonTop(
    in := modulein.DI.BTN3,
    name := name + ' button top'
  );
  buttonMid(
    in := modulein.DI.BTN2,
    name := name + ' button middle'
  );
  buttonBot(
    in := modulein.DI.BTN1,
    name := name + ' button bottom'
  );

  IF buttonMid.press AND NOT(prevPressMid) THEN
    tempEdit := NOT(tempEdit);
  END_IF;

  (* Auto-exit setpoint edit mode after editTimeout of inactivity *)
  _editTimer(
    IN := tempEdit AND (NOT buttonTop.click) AND (NOT buttonBot.click) AND (NOT buttonMid.press),
    PT := editTimeout
  );
  IF tempEdit AND _editTimer.Q THEN
    tempEdit := false;
  END_IF;

  IF buttonTop.click AND NOT(prevPressTop) AND NOT(tempEdit) THEN
    displayMode := (displayMode + 2) MOD 3;
  END_IF;

  IF buttonBot.click AND NOT(prevPressBot) AND NOT(tempEdit) THEN
    displayMode := (displayMode + 1) MOD 3;
  END_IF;

  moduleout.DISP.cont.blink11 := tempEdit;
  moduleout.DISP.cont.blink12 := tempEdit;
  moduleout.DISP.units1 := 1;

  IF tempEdit THEN
    moduleout.DISP.val1 := REAL_TO_INT(setTemp * 10);
    IF buttonTop.click THEN
      setTemp := MAX(MIN(setTemp + 0.5, _effMax), _effMin);
    ELSIF buttonBot.click THEN
      setTemp := MAX(MIN(setTemp - 0.5, _effMax), _effMin);
    END_IF;
  ELSE
    moduleout.DISP.val1 := REAL_TO_INT(roomTemp.out * 10);
  END_IF;

  CASE displayMode OF
    0:
      moduleout.DISP.val2 := REAL_TO_INT(roomHumidity.out * 10);
      moduleout.DISP.units2 := 3; (* humidity units *)
    1:
      moduleout.DISP.val2 := REAL_TO_INT(floorTemp.out * 10);
      moduleout.DISP.units2 := 1; (* temperature units *)
    2:
      moduleout.DISP.val2 := REAL_TO_INT(roomCO2);
      moduleout.DISP.units2 := 6; (* CO2 units *)
  END_CASE;

  prevPressTop := buttonTop.click;
  prevPressMid := buttonMid.press;
  prevPressBot := buttonBot.click;

  (* 3. Publish final values & update shadow copies *)
  setTempOut := setTemp;
  hvacEnabled := hvacOn;
  roomTempOut := roomTemp.out;
  floorTempOut := floorTemp.out;
  roomTempValid := modulein.STAT.VLDT;
  floorTempValid := modulein.STAT.VLD1;

  apiSetTemp := setTemp;
  apiHvacMode := hvacOn;
  _prevApiSetTemp := setTemp;
  _prevApiHvacMode := hvacOn;

END_FUNCTION_BLOCK
