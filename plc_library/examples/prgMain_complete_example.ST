(* Universal Complete Example: Wiring All Major Entity & Hardware Blocks in prgMain.ST

   Demonstrates:
   1. fb_HAManifest            (password-protected unlimited auto-discovery without WWW/)
   2. UNFORMATTED_API_JSON     (optional %S355.4 flag shrinking JSON payloads ~30-40% on FW v7.6+)
   3. fb_HAButton + fb_HALight (HA-exposed wall switch + ceiling light with auto-off timer)
   4. fb_HARelay               (outdoor light typed 'light' + PLC-safe timed irrigation pump)
   5. fb_HACJC0201B            (single-switch C-JC-0201B blind actuator with local buttons)
   6. fb_HAJalousieController  (multi-switch blind controlled from 2 wall locations)
   7. fb_HACIR0203M / CIT0200S (CIB multi-I/O & 2-button wall switch modules)
   8. fb_HAWaterValve          (motorized main water shutoff valve)
   9. fb_HASensor*             (Energy Dashboard power/energy meter, PIR, lux, depth, pressure)
  10. fb_HAJablotron           (Jablotron JA-107K alarm with Arm Away/Home, PGs, and doors)

   Copy the VAR declarations and body calls you need into your Mosaic prgMain.ST.
   Replace placeholder I/O variables (di_*, do_*, ai_*, cib_*, CH2_uni) with your IOConfigurator symbols.

   VAR declarations in prgMain:
     haManifest       : fb_HAManifest;

     btnLiving        : fb_HAButton;
     lightLiving      : fb_HALight;
     lightGarden      : fb_HARelay;
     pumpIrrigation   : fb_HARelay;

     blindKitchen     : fb_HACJC0201B;
     btnTerraceUp1    : fb_HALocalButton;
     btnTerraceDw1    : fb_HALocalButton;
     btnTerraceUp2    : fb_HALocalButton;
     btnTerraceDw2    : fb_HALocalButton;
     blindTerrace     : fb_HAJalousieController;

     cirUtility       : fb_HACIR0203M;
     citBedroom       : fb_HACIT0200S;
     valveWaterMain   : fb_HAWaterValve;

     pirHall          : fb_HASensorPir;
     luxOutdoor       : fb_HASensorLight;
     cisternDepth     : fb_HASensorDepth;
     waterPressure    : fb_HASensorPressure;
     meterPowerW      : fb_HASensor;
     meterEnergyKwh   : fb_HASensor;

     alarm            : fb_HAJablotron;
*)

  (* 1. Password-protected unlimited-object manifest server (auto-discovered as Main.haManifest) *)
  haManifest();
  (* Optional CP-2000 FW v7.6+ optimization: removes JSON whitespace (~30-40% smaller responses) *)
  (* UNFORMATTED_API_JSON := true; *)

  (* 2. Indoor light + HA-exposed wall button (click/press events + virtual HA click triggers) *)
  btnLiving(in := di_living_btn, name := 'Living wall button');
  lightLiving(
    lightToggle := btnLiving.click,
    timeLimit   := T#0s,
    name        := 'Living ceiling',
    area        := 'Livingroom',
    icon        := 'mdi:ceiling-light',
    out         => do_living_light
  );

  (* 3. Outdoor light wired on a relay (entityType := 'light') + PLC-safe timed irrigation pump *)
  lightGarden(
    entityType      := 'light',
    class           := 'onoff',
    name            := 'Garden path light',
    area            := 'Garden',
    icon            := 'mdi:outdoor-lamp',
    pulseTime       := T#0s,
    out             => do_garden_light
  );
  pumpIrrigation(
    entityType      := 'switch',
    class           := 'switch',
    name            := 'Lawn irrigation',
    area            := 'Garden',
    icon            := 'mdi:sprinkler',
    pulseTime       := T#10m,
    autoOffOnManual := true, (* even regular Turn On auto-stops after 10 min inside PLC *)
    out             => do_irrigation_pump
  );

  (* 4. Turnkey C-JC-0201B blind (local DI1/DI2 buttons use zero-API fb_HALocalButton) *)
  blindKitchen.jalousie.class    := 'blind';
  blindKitchen.jalousie.upDwTime := T#45s;
  blindKitchen(
    name      := 'Kitchen blind',
    area      := 'Kitchen',
    modulein  := cib_cjc_kitchen_IN,
    moduleout => cib_cjc_kitchen_OUT
  );

  (* 5. Multi-switch blind operated from 2 separate wall switch pairs *)
  btnTerraceUp1(in := di_terrace_up1, name := 'Terrace up 1');
  btnTerraceDw1(in := di_terrace_dw1, name := 'Terrace dw 1');
  btnTerraceUp2(in := di_terrace_up2, name := 'Terrace up 2');
  btnTerraceDw2(in := di_terrace_dw2, name := 'Terrace dw 2');
  blindTerrace.jalousie.class    := 'blind';
  blindTerrace.jalousie.upDwTime := T#60s;
  blindTerrace(
    name      := 'Terrace blind',
    area      := 'Livingroom',
    upClick1  := btnTerraceUp1.click,
    upPress1  := btnTerraceUp1.press,
    dwClick1  := btnTerraceDw1.click,
    dwPress1  := btnTerraceDw1.press,
    upClick2  := btnTerraceUp2.click,
    upPress2  := btnTerraceUp2.press,
    dwClick2  := btnTerraceDw2.click,
    dwPress2  := btnTerraceDw2.press,
    moduleout => cib_cjc_terrace_OUT
  );

  (* 6. Multi-I/O CIB modules: C-IR-0203M (2x DI + 2x Relay) & C-IT-0200S (2x DI wall switch)
        Minimalist hardware wrappers: configure or wire child entities via direct ST dot-access *)
  cirUtility.relay1.name        := 'Utility light';
  cirUtility.relay1.entityType  := 'light';
  cirUtility.relay1.relayToggle := cirUtility.button1.click;
  cirUtility.relay2.name        := 'Exhaust fan';
  cirUtility.relay2.pulseTime   := T#15m;
  cirUtility(
    name      := 'Utility I/O',
    area      := 'Utility',
    modulein  := cib_cir_utility_IN,
    moduleout => cib_cir_utility_OUT
  );

  citBedroom.button1.name := 'Bedside 1';
  citBedroom.button2.name := 'Bedside 2';
  citBedroom(
    name     := 'Bedroom switch',
    area     := 'Bedroom',
    modulein := cib_cit_bedroom_IN
  );

  (* 7. Motorized water shutoff valve *)
  valveWaterMain(
    name          := 'Main water valve',
    area          := 'Utility',
    openCloseTime := T#12s,
    outOpen       => do_water_open,
    outClose      => do_water_close
  );

  (* 8. Sensors & Home Assistant Energy Dashboard power/energy meter *)
  pirHall(in := di_pir_hall_nc, delay := T#0.5s, name := 'Hall PIR', area := 'Hall');
  luxOutdoor(in := ai_lux_outdoor, minLevel := 200, name := 'Outdoor lux', area := 'Garden');
  cisternDepth(in := ai_cistern_cm, filterTime := T#5s, name := 'Rainwater level', area := 'Garden');
  waterPressure(in := ai_pressure_bar, filterTime := T#3s, name := 'Water pressure', area := 'Utility');

  meterPowerW(
    in         := ai_house_power_w,
    units      := 'W',
    class      := 'power',
    stateClass := 'measurement',
    precision  := 0,
    name       := 'House power',
    area       := 'Utility'
  );
  meterEnergyKwh(
    in         := ai_house_energy_kwh,
    units      := 'kWh',
    class      := 'energy',
    stateClass := 'total_increasing',
    precision  := 2,
    name       := 'House total energy',
    area       := 'Utility'
  );

  (* 9. Jablotron JA-107K alarm panel (requires JablotronLib + TXF 689 14 PLC license) *)
  alarm(
    name            := 'Home Alarm',
    area            := 'Security',
    channelCode     := CH2_uni,
    userCode        := '1234',
    section1Name    := 'House',
    section1Enabled := true,
    section1FloodIn := alarm.prfState[30] OR alarm.prfState[31],
    section2Name    := 'Garage',
    section2Enabled := true,
    section3Enabled := false,
    section4Enabled := false,
    section5Enabled := false,
    PG1Name         := 'Garage gate pulse',
    PG1Enabled      := true,
    PG2Enabled      := false,
    PG3Enabled      := false,
    PG4Enabled      := false,
    PG5Enabled      := false,
    PG6Enabled      := false,
    PG7Enabled      := false,
    perf1Idx        := 1,
    perf1Name       := 'Front door',
    perf1Class      := 'door',
    perf2Idx        := 7,
    perf2Name       := 'Garage door',
    perf2Class      := 'garage_door'
  );
