(* Universal Example: Wiring Equitherm Floor Heating & Local Blind Buttons in prgMain.ST

   Shows how to combine:
   - fb_HACRC0003R       (wall thermostat & display; buttons kept local via fb_HALocalButton)
   - fb_HARoomHeating    (per-room air + floor temperature controller)
   - fb_HAHeatingManager (central 1..16 zone anti-cycling heat-pump manager)
   - fb_HACHC0201FE      (proportional C-HC-0201F-E heating valve actuators)
   - fb_HALocalButton    (local non-API wall switches for blinds to save TecoApi.pub budget)
   - fb_HAJalousie       (lean cover wrapper with closed-loop position slider)

   VAR declarations in prgMain:
     haManifest     : fb_HAManifest;
     heatingManager : fb_HAHeatingManager;
     crcLiving      : fb_HACRC0003R;
     crcBath        : fb_HACRC0003R;
     crcBed         : fb_HACRC0003R;
     heatLiving     : fb_HARoomHeating;
     heatBath       : fb_HARoomHeating;
     heatBed        : fb_HARoomHeating;
     valveLiving    : fb_HACHC0201FE;
     valveBath      : fb_HACHC0201FE;
     valveBed       : fb_HACHC0201FE;

     zArea          : ARRAY [1..16] OF real;
     zReqPos        : ARRAY [1..16] OF real;
     zMaxOpen       : ARRAY [1..16] OF real;
     zDeficit       : ARRAY [1..16] OF real;
     zFloorOverTemp : ARRAY [1..16] OF bool;
     zPriority      : ARRAY [1..16] OF usint;
     zActive        : ARRAY [1..16] OF bool;

     btnBlindLivingUp   : fb_HALocalButton;
     btnBlindLivingDown : fb_HALocalButton;
     blindLiving        : fb_HAJalousie;
*)

  (* 0. Optional: password-protected unlimited auto-discovery + compact JSON (FW v7.6+) *)
  haManifest();
  (* UNFORMATTED_API_JSON := true; *)

  (* 1. Wall thermostats (C-RC-0003R) *)
  crcLiving(
    name := 'Livingroom',
    modulein := cib_rc_living_IN,
    heatingActive := heatLiving.heatingActive,
    moduleout => cib_rc_living_OUT
  );
  crcBath(
    name := 'Bathroom',
    modulein := cib_rc_bath_IN,
    heatingActive := heatBath.heatingActive,
    moduleout => cib_rc_bath_OUT
  );
  crcBed(
    name := 'Bedroom',
    modulein := cib_rc_bed_IN,
    heatingActive := heatBed.heatingActive,
    moduleout => cib_rc_bed_OUT
  );

  (* 2. Per-room controllers (adjust maxFloorTemp to floor covering: 27 C vinyl / 29-33 C tile) *)
  heatLiving(
    roomTemp := crcLiving.roomTempOut,
    floorTemp := crcLiving.floorTempOut,
    setTemp := crcLiving.setTempOut,
    hvacEnabled := crcLiving.hvacEnabled,
    heatingSeason := heatingManager.heatingSeason,
    roomTempValid := crcLiving.roomTempValid,
    floorTempValid := crcLiving.floorTempValid,
    hysteresis := 0.3,
    maxFloorTemp := 27.0,
    maxOpen := 85.0
  );
  heatBath(
    roomTemp := crcBath.roomTempOut,
    floorTemp := crcBath.floorTempOut,
    setTemp := crcBath.setTempOut,
    hvacEnabled := crcBath.hvacEnabled,
    heatingSeason := heatingManager.heatingSeason,
    roomTempValid := crcBath.roomTempValid,
    floorTempValid := crcBath.floorTempValid,
    hysteresis := 0.3,
    minFloorTemp := 23.0,
    maxFloorTemp := 33.0,
    maxOpen := 100.0
  );
  heatBed(
    roomTemp := crcBed.roomTempOut,
    floorTemp := crcBed.floorTempOut,
    setTemp := crcBed.setTempOut,
    hvacEnabled := crcBed.hvacEnabled,
    heatingSeason := heatingManager.heatingSeason,
    roomTempValid := crcBed.roomTempValid,
    floorTempValid := crcBed.floorTempValid,
    hysteresis := 0.4,
    maxFloorTemp := 27.0,
    maxOpen := 80.0
  );

  (* 3. Central heat-pump anti-cycling manager (unused slots 4..16 stay 0.0) *)
  zArea[1] := 35.0; zMaxOpen[1] := 85.0;  zPriority[1] := 2; (* Livingroom - 2nd bypass prio *)
  zArea[2] := 12.0; zMaxOpen[2] := 100.0; zPriority[2] := 3; (* Bathroom   - 1st bypass prio *)
  zArea[3] := 18.0; zMaxOpen[3] := 80.0;  zPriority[3] := 0; (* Bedroom    - never bypass *)

  zReqPos[1] := heatLiving.reqPosition; zDeficit[1] := heatLiving.tempDeficit; zFloorOverTemp[1] := heatLiving.floorOverTemp; zActive[1] := heatLiving.heatingActive;
  zReqPos[2] := heatBath.reqPosition;   zDeficit[2] := heatBath.tempDeficit;   zFloorOverTemp[2] := heatBath.floorOverTemp;   zActive[2] := heatBath.heatingActive;
  zReqPos[3] := heatBed.reqPosition;    zDeficit[3] := heatBed.tempDeficit;    zFloorOverTemp[3] := heatBed.floorOverTemp;    zActive[3] := heatBed.heatingActive;

  heatingManager(
    name := 'Heating Manager',
    area := 'Heating',
    defaultMinOpenPct := 35.0,
    defaultIdleOpenPct := 10.0,
    maxBypassOvershoot := 1.5,
    zoneArea := zArea,
    zoneReqPos := zReqPos,
    zoneMaxOpen := zMaxOpen,
    zoneDeficit := zDeficit,
    zoneFloorOverTemp := zFloorOverTemp,
    zonePriority := zPriority,
    zoneActive := zActive
  );

  (* 4. Proportional heating valves (C-HC-0201F-E) *)
  valveLiving(
    name := 'Valve livingroom',
    setPosition := heatingManager.zoneOutPos[1],
    modulein := cib_hc_living_IN,
    area := 'Livingroom',
    moduleout => cib_hc_living_OUT
  );
  valveBath(
    name := 'Valve bathroom',
    setPosition := heatingManager.zoneOutPos[2],
    modulein := cib_hc_bath_IN,
    area := 'Bathroom',
    moduleout => cib_hc_bath_OUT
  );
  valveBed(
    name := 'Valve bedroom',
    setPosition := heatingManager.zoneOutPos[3],
    modulein := cib_hc_bed_IN,
    area := 'Bedroom',
    moduleout => cib_hc_bed_OUT
  );

  (* 5. Blinds with local non-API wall switches (saves 14 PUBLIC_API vars per blind!)
        Note: do NOT wire btn.click to `stop` - fb_iJalousie stops an in-progress run
        natively on rotUp/rotDw; wiring click to `stop` would cancel slat tilting! *)
  btnBlindLivingUp(in := di_blind_living_up, name := 'Blind living up');
  btnBlindLivingDown(in := di_blind_living_down, name := 'Blind living down');
  blindLiving(
    rotUp := btnBlindLivingUp.click,
    up := btnBlindLivingUp.press,
    rotDw := btnBlindLivingDown.click,
    dw := btnBlindLivingDown.press,
    name := 'Livingroom blind',
    class := 'blind',
    area := 'Livingroom',
    outUp => do_blind_living_up,
    outDw => do_blind_living_down
  );
