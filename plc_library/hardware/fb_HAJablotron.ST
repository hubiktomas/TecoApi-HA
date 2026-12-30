(* Hardware wrapper for Jablotron JA-107K alarm panel via Tecomat JablotronLib (fbJablotron107).
   Exposes up to 5 alarm sections (Arm Away, Arm Home/Partial, Disarm, status + safety flags),
   up to 7 programmable outputs (PG1..PG7 switches), and up to 5 configurable perimeter door/gate
   sensors mapped by Jablotron peripheral index (1..239; 0 = disabled).
   Also outputs the full prfState[0..239] array so any additional Jablotron detector can be wired
   directly in prgMain.ST (for example into section1FloodIn..section5FloodIn).
   Requires Mosaic library: JablotronLib (fbJablotron107, T_JAB107_SYSTEM_DATA). *)

FUNCTION_BLOCK fb_HAJablotron
  VAR_INPUT
    name            : string [48] := 'Alarm';   (* HA alarm device display name *)
    area            : string [32] := '';        (* optional HA room / suggested_area *)
    channelCode     : uint;                     (* serial channel code configured for Jablotron, e.g. CH2_uni *)
    userCode        : string [8] := '';         (* Jablotron user/master code, e.g. '1234' or '1*1234' *)

    section1Name    : string [32] := 'Section 1'; (* display name for alarm section 1 *)
    section1Enabled : bool := true;               (* FALSE hides section 1 in HA *)
    section1Arm     : bool R_EDGE;                (* rising edge full-arms section 1 *)
    section1ArmPart : bool R_EDGE;                (* rising edge partially-arms section 1 (Arm Home) *)
    section1Disarm  : bool R_EDGE;                (* rising edge disarms section 1 *)
    section1FloodIn : bool := false;              (* optional flood detector input for section 1 *)

    section2Name    : string [32] := 'Section 2'; (* display name for alarm section 2 *)
    section2Enabled : bool := true;               (* FALSE hides section 2 in HA *)
    section2Arm     : bool R_EDGE;                (* rising edge full-arms section 2 *)
    section2ArmPart : bool R_EDGE;                (* rising edge partially-arms section 2 (Arm Home) *)
    section2Disarm  : bool R_EDGE;                (* rising edge disarms section 2 *)
    section2FloodIn : bool := false;              (* optional flood detector input for section 2 *)

    section3Name    : string [32] := 'Section 3'; (* display name for alarm section 3 *)
    section3Enabled : bool := true;               (* FALSE hides section 3 in HA *)
    section3Arm     : bool R_EDGE;                (* rising edge full-arms section 3 *)
    section3ArmPart : bool R_EDGE;                (* rising edge partially-arms section 3 (Arm Home) *)
    section3Disarm  : bool R_EDGE;                (* rising edge disarms section 3 *)
    section3FloodIn : bool := false;              (* optional flood detector input for section 3 *)

    section4Name    : string [32] := 'Section 4'; (* display name for alarm section 4 *)
    section4Enabled : bool := true;               (* FALSE hides section 4 in HA *)
    section4Arm     : bool R_EDGE;                (* rising edge full-arms section 4 *)
    section4ArmPart : bool R_EDGE;                (* rising edge partially-arms section 4 (Arm Home) *)
    section4Disarm  : bool R_EDGE;                (* rising edge disarms section 4 *)
    section4FloodIn : bool := false;              (* optional flood detector input for section 4 *)

    section5Name    : string [32] := 'Section 5'; (* display name for alarm section 5 *)
    section5Enabled : bool := true;               (* FALSE hides section 5 in HA *)
    section5Arm     : bool R_EDGE;                (* rising edge full-arms section 5 *)
    section5ArmPart : bool R_EDGE;                (* rising edge partially-arms section 5 (Arm Home) *)
    section5Disarm  : bool R_EDGE;                (* rising edge disarms section 5 *)
    section5FloodIn : bool := false;              (* optional flood detector input for section 5 *)

    PG1Name         : string [32] := 'PG 1'; (* display name for programmable output PG 1 *)
    PG1Enabled      : bool := true;          (* FALSE hides PG 1 switch in HA *)
    PG1On           : bool R_EDGE;           (* rising edge turns PG 1 ON *)
    PG1Off          : bool R_EDGE;           (* rising edge turns PG 1 OFF *)

    PG2Name         : string [32] := 'PG 2'; (* display name for programmable output PG 2 *)
    PG2Enabled      : bool := true;          (* FALSE hides PG 2 switch in HA *)
    PG2On           : bool R_EDGE;           (* rising edge turns PG 2 ON *)
    PG2Off          : bool R_EDGE;           (* rising edge turns PG 2 OFF *)

    PG3Name         : string [32] := 'PG 3'; (* display name for programmable output PG 3 *)
    PG3Enabled      : bool := true;          (* FALSE hides PG 3 switch in HA *)
    PG3On           : bool R_EDGE;           (* rising edge turns PG 3 ON *)
    PG3Off          : bool R_EDGE;           (* rising edge turns PG 3 OFF *)

    PG4Name         : string [32] := 'PG 4'; (* display name for programmable output PG 4 *)
    PG4Enabled      : bool := true;          (* FALSE hides PG 4 switch in HA *)
    PG4On           : bool R_EDGE;           (* rising edge turns PG 4 ON *)
    PG4Off          : bool R_EDGE;           (* rising edge turns PG 4 OFF *)

    PG5Name         : string [32] := 'PG 5'; (* display name for programmable output PG 5 *)
    PG5Enabled      : bool := true;          (* FALSE hides PG 5 switch in HA *)
    PG5On           : bool R_EDGE;           (* rising edge turns PG 5 ON *)
    PG5Off          : bool R_EDGE;           (* rising edge turns PG 5 OFF *)

    PG6Name         : string [32] := 'PG 6'; (* display name for programmable output PG 6 *)
    PG6Enabled      : bool := true;          (* FALSE hides PG 6 switch in HA *)
    PG6On           : bool R_EDGE;           (* rising edge turns PG 6 ON *)
    PG6Off          : bool R_EDGE;           (* rising edge turns PG 6 OFF *)

    PG7Name         : string [32] := 'PG 7'; (* display name for programmable output PG 7 *)
    PG7Enabled      : bool := true;          (* FALSE hides PG 7 switch in HA *)
    PG7On           : bool R_EDGE;           (* rising edge turns PG 7 ON *)
    PG7Off          : bool R_EDGE;           (* rising edge turns PG 7 OFF *)

    perf1Idx        : usint := 0;            (* peripheral 1 index in prf.state[1..239]; 0 = disabled *)
    perf1Name       : string [32] := '';     (* display name for peripheral 1 sensor in HA *)
    perf1Class      : string [16] := 'door'; (* HA binary_sensor class: 'door', 'garage_door', 'window', 'opening' *)

    perf2Idx        : usint := 0;            (* peripheral 2 index in prf.state[1..239]; 0 = disabled *)
    perf2Name       : string [32] := '';     (* display name for peripheral 2 sensor in HA *)
    perf2Class      : string [16] := 'door'; (* HA binary_sensor class for peripheral 2 *)

    perf3Idx        : usint := 0;            (* peripheral 3 index in prf.state[1..239]; 0 = disabled *)
    perf3Name       : string [32] := '';     (* display name for peripheral 3 sensor in HA *)
    perf3Class      : string [16] := 'door'; (* HA binary_sensor class for peripheral 3 *)

    perf4Idx        : usint := 0;            (* peripheral 4 index in prf.state[1..239]; 0 = disabled *)
    perf4Name       : string [32] := '';     (* display name for peripheral 4 sensor in HA *)
    perf4Class      : string [16] := 'door'; (* HA binary_sensor class for peripheral 4 *)

    perf5Idx        : usint := 0;            (* peripheral 5 index in prf.state[1..239]; 0 = disabled *)
    perf5Name       : string [32] := '';     (* display name for peripheral 5 sensor in HA *)
    perf5Class      : string [16] := 'door'; (* HA binary_sensor class for peripheral 5 *)
  END_VAR
  VAR_OUTPUT
    comOk                 : bool;                    (* TRUE while communication with Jablotron panel is healthy *)
    commErr               : bool;                    (* TRUE when fbJablotron107 reports a communication error *)
    errTxt                : string [80];             (* last error text from fbJablotron107 *)
    prfState              : ARRAY [0..239] OF bool;  (* full Jablotron peripheral status array for custom wiring *)

    PG1Status             : bool; (* live state of PG 1 *)
    PG2Status             : bool; (* live state of PG 2 *)
    PG3Status             : bool; (* live state of PG 3 *)
    PG4Status             : bool; (* live state of PG 4 *)
    PG5Status             : bool; (* live state of PG 5 *)
    PG6Status             : bool; (* live state of PG 6 *)
    PG7Status             : bool; (* live state of PG 7 *)

    section1Off           : bool; (* section 1 disabled / off *)
    section1Blocked       : bool; (* section 1 blocked after alarm *)
    section1Service       : bool; (* section 1 in service mode *)
    section1Ready         : bool; (* section 1 disarmed and ready *)
    section1ArmedPart     : bool; (* section 1 partially armed *)
    section1Armed         : bool; (* section 1 fully armed *)
    section1Maintenance   : bool; (* section 1 in maintenance mode *)
    section1IntWarning    : bool; (* section 1 internal siren warning *)
    section1ExtWarning    : bool; (* section 1 external siren warning *)
    section1FireAlarm     : bool; (* section 1 fire alarm active *)
    section1IntruderAlarm : bool; (* section 1 intruder alarm active *)
    section1PanicAlarm    : bool; (* section 1 panic alarm active *)
    section1FloodAlarm    : bool; (* section 1 flood alarm active *)

    section2Off           : bool; (* section 2 disabled / off *)
    section2Blocked       : bool; (* section 2 blocked after alarm *)
    section2Service       : bool; (* section 2 in service mode *)
    section2Ready         : bool; (* section 2 disarmed and ready *)
    section2ArmedPart     : bool; (* section 2 partially armed *)
    section2Armed         : bool; (* section 2 fully armed *)
    section2Maintenance   : bool; (* section 2 in maintenance mode *)
    section2IntWarning    : bool; (* section 2 internal siren warning *)
    section2ExtWarning    : bool; (* section 2 external siren warning *)
    section2FireAlarm     : bool; (* section 2 fire alarm active *)
    section2IntruderAlarm : bool; (* section 2 intruder alarm active *)
    section2PanicAlarm    : bool; (* section 2 panic alarm active *)
    section2FloodAlarm    : bool; (* section 2 flood alarm active *)

    section3Off           : bool; (* section 3 disabled / off *)
    section3Blocked       : bool; (* section 3 blocked after alarm *)
    section3Service       : bool; (* section 3 in service mode *)
    section3Ready         : bool; (* section 3 disarmed and ready *)
    section3ArmedPart     : bool; (* section 3 partially armed *)
    section3Armed         : bool; (* section 3 fully armed *)
    section3Maintenance   : bool; (* section 3 in maintenance mode *)
    section3IntWarning    : bool; (* section 3 internal siren warning *)
    section3ExtWarning    : bool; (* section 3 external siren warning *)
    section3FireAlarm     : bool; (* section 3 fire alarm active *)
    section3IntruderAlarm : bool; (* section 3 intruder alarm active *)
    section3PanicAlarm    : bool; (* section 3 panic alarm active *)
    section3FloodAlarm    : bool; (* section 3 flood alarm active *)

    section4Off           : bool; (* section 4 disabled / off *)
    section4Blocked       : bool; (* section 4 blocked after alarm *)
    section4Service       : bool; (* section 4 in service mode *)
    section4Ready         : bool; (* section 4 disarmed and ready *)
    section4ArmedPart     : bool; (* section 4 partially armed *)
    section4Armed         : bool; (* section 4 fully armed *)
    section4Maintenance   : bool; (* section 4 in maintenance mode *)
    section4IntWarning    : bool; (* section 4 internal siren warning *)
    section4ExtWarning    : bool; (* section 4 external siren warning *)
    section4FireAlarm     : bool; (* section 4 fire alarm active *)
    section4IntruderAlarm : bool; (* section 4 intruder alarm active *)
    section4PanicAlarm    : bool; (* section 4 panic alarm active *)
    section4FloodAlarm    : bool; (* section 4 flood alarm active *)

    section5Off           : bool; (* section 5 disabled / off *)
    section5Blocked       : bool; (* section 5 blocked after alarm *)
    section5Service       : bool; (* section 5 in service mode *)
    section5Ready         : bool; (* section 5 disarmed and ready *)
    section5ArmedPart     : bool; (* section 5 partially armed *)
    section5Armed         : bool; (* section 5 fully armed *)
    section5Maintenance   : bool; (* section 5 in maintenance mode *)
    section5IntWarning    : bool; (* section 5 internal siren warning *)
    section5ExtWarning    : bool; (* section 5 external siren warning *)
    section5FireAlarm     : bool; (* section 5 fire alarm active *)
    section5IntruderAlarm : bool; (* section 5 intruder alarm active *)
    section5PanicAlarm    : bool; (* section 5 panic alarm active *)
    section5FloodAlarm    : bool; (* section 5 flood alarm active *)

    perf1Open             : bool; (* peripheral 1 state when perf1Idx in 1..239 *)
    perf2Open             : bool; (* peripheral 2 state when perf2Idx in 1..239 *)
    perf3Open             : bool; (* peripheral 3 state when perf3Idx in 1..239 *)
    perf4Open             : bool; (* peripheral 4 state when perf4Idx in 1..239 *)
    perf5Open             : bool; (* peripheral 5 state when perf5Idx in 1..239 *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiName            {PUBLIC_API} : string [48] := 'Alarm'; (* [R] HA alarm device name *)
    apiType            {PUBLIC_API} : string [16] := 'alarm'; (* [R] identifies alarm panel to HA *)
    apiArea            {PUBLIC_API} : string [32] := '';      (* [R] HA room / suggested_area *)
    apiComOk           {PUBLIC_API} : bool := false;          (* [R] TRUE while RS-485 link & license are OK *)
    apiCommErr         {PUBLIC_API} : bool := false;          (* [R] TRUE when fbJablotron107 reports comm error *)

    apiSection1Name    {PUBLIC_API} : string [32] := 'Section 1'; (* [R] HA name for section 1 *)
    apiSection2Name    {PUBLIC_API} : string [32] := 'Section 2'; (* [R] HA name for section 2 *)
    apiSection3Name    {PUBLIC_API} : string [32] := 'Section 3'; (* [R] HA name for section 3 *)
    apiSection4Name    {PUBLIC_API} : string [32] := 'Section 4'; (* [R] HA name for section 4 *)
    apiSection5Name    {PUBLIC_API} : string [32] := 'Section 5'; (* [R] HA name for section 5 *)

    apiSection1Enabled {PUBLIC_API} : bool := true; (* [R] TRUE enables section 1 in HA *)
    apiSection2Enabled {PUBLIC_API} : bool := true; (* [R] TRUE enables section 2 in HA *)
    apiSection3Enabled {PUBLIC_API} : bool := true; (* [R] TRUE enables section 3 in HA *)
    apiSection4Enabled {PUBLIC_API} : bool := true; (* [R] TRUE enables section 4 in HA *)
    apiSection5Enabled {PUBLIC_API} : bool := true; (* [R] TRUE enables section 5 in HA *)

    apiPG1Name         {PUBLIC_API} : string [32] := 'PG 1'; (* [R] HA name for PG 1 *)
    apiPG2Name         {PUBLIC_API} : string [32] := 'PG 2'; (* [R] HA name for PG 2 *)
    apiPG3Name         {PUBLIC_API} : string [32] := 'PG 3'; (* [R] HA name for PG 3 *)
    apiPG4Name         {PUBLIC_API} : string [32] := 'PG 4'; (* [R] HA name for PG 4 *)
    apiPG5Name         {PUBLIC_API} : string [32] := 'PG 5'; (* [R] HA name for PG 5 *)
    apiPG6Name         {PUBLIC_API} : string [32] := 'PG 6'; (* [R] HA name for PG 6 *)
    apiPG7Name         {PUBLIC_API} : string [32] := 'PG 7'; (* [R] HA name for PG 7 *)

    apiPG1Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 1 switch in HA *)
    apiPG2Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 2 switch in HA *)
    apiPG3Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 3 switch in HA *)
    apiPG4Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 4 switch in HA *)
    apiPG5Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 5 switch in HA *)
    apiPG6Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 6 switch in HA *)
    apiPG7Enabled      {PUBLIC_API} : bool := true; (* [R] TRUE enables PG 7 switch in HA *)

    apiPG1On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 1 ON *)
    apiPG1Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 1 OFF *)
    apiPG2On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 2 ON *)
    apiPG2Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 2 OFF *)
    apiPG3On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 3 ON *)
    apiPG3Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 3 OFF *)
    apiPG4On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 4 ON *)
    apiPG4Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 4 OFF *)
    apiPG5On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 5 ON *)
    apiPG5Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 5 OFF *)
    apiPG6On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 6 ON *)
    apiPG6Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 6 OFF *)
    apiPG7On           {PUBLIC_API} : bool; (* [Pulse W] turn PG 7 ON *)
    apiPG7Off          {PUBLIC_API} : bool; (* [Pulse W] turn PG 7 OFF *)

    apiSection1Arm     {PUBLIC_API} : bool; (* [Pulse W] full-arm section 1 (Arm Away) *)
    apiSection1ArmPart {PUBLIC_API} : bool; (* [Pulse W] partial-arm section 1 (Arm Home) *)
    apiSection1Disarm  {PUBLIC_API} : bool; (* [Pulse W] disarm section 1 *)
    apiSection2Arm     {PUBLIC_API} : bool; (* [Pulse W] full-arm section 2 (Arm Away) *)
    apiSection2ArmPart {PUBLIC_API} : bool; (* [Pulse W] partial-arm section 2 (Arm Home) *)
    apiSection2Disarm  {PUBLIC_API} : bool; (* [Pulse W] disarm section 2 *)
    apiSection3Arm     {PUBLIC_API} : bool; (* [Pulse W] full-arm section 3 (Arm Away) *)
    apiSection3ArmPart {PUBLIC_API} : bool; (* [Pulse W] partial-arm section 3 (Arm Home) *)
    apiSection3Disarm  {PUBLIC_API} : bool; (* [Pulse W] disarm section 3 *)
    apiSection4Arm     {PUBLIC_API} : bool; (* [Pulse W] full-arm section 4 (Arm Away) *)
    apiSection4ArmPart {PUBLIC_API} : bool; (* [Pulse W] partial-arm section 4 (Arm Home) *)
    apiSection4Disarm  {PUBLIC_API} : bool; (* [Pulse W] disarm section 4 *)
    apiSection5Arm     {PUBLIC_API} : bool; (* [Pulse W] full-arm section 5 (Arm Away) *)
    apiSection5ArmPart {PUBLIC_API} : bool; (* [Pulse W] partial-arm section 5 (Arm Home) *)
    apiSection5Disarm  {PUBLIC_API} : bool; (* [Pulse W] disarm section 5 *)

    apiPG1Status             {PUBLIC_API} : bool; (* [R] live PG 1 state *)
    apiPG2Status             {PUBLIC_API} : bool; (* [R] live PG 2 state *)
    apiPG3Status             {PUBLIC_API} : bool; (* [R] live PG 3 state *)
    apiPG4Status             {PUBLIC_API} : bool; (* [R] live PG 4 state *)
    apiPG5Status             {PUBLIC_API} : bool; (* [R] live PG 5 state *)
    apiPG6Status             {PUBLIC_API} : bool; (* [R] live PG 6 state *)
    apiPG7Status             {PUBLIC_API} : bool; (* [R] live PG 7 state *)

    apiSection1Off           {PUBLIC_API} : bool; (* [R] section 1 off *)
    apiSection1Blocked       {PUBLIC_API} : bool; (* [R] section 1 blocked *)
    apiSection1Service       {PUBLIC_API} : bool; (* [R] section 1 service mode *)
    apiSection1Ready         {PUBLIC_API} : bool; (* [R] section 1 ready / disarmed *)
    apiSection1ArmedPart     {PUBLIC_API} : bool; (* [R] section 1 partially armed *)
    apiSection1Armed         {PUBLIC_API} : bool; (* [R] section 1 fully armed *)
    apiSection1Maintenance   {PUBLIC_API} : bool; (* [R] section 1 maintenance mode *)
    apiSection1IntWarning    {PUBLIC_API} : bool; (* [R] section 1 internal warning *)
    apiSection1ExtWarning    {PUBLIC_API} : bool; (* [R] section 1 external warning *)
    apiSection1FireAlarm     {PUBLIC_API} : bool; (* [R] section 1 fire alarm *)
    apiSection1IntruderAlarm {PUBLIC_API} : bool; (* [R] section 1 intruder alarm *)
    apiSection1PanicAlarm    {PUBLIC_API} : bool; (* [R] section 1 panic alarm *)
    apiSection1FloodAlarm    {PUBLIC_API} : bool; (* [R] section 1 flood alarm *)

    apiSection2Off           {PUBLIC_API} : bool; (* [R] section 2 off *)
    apiSection2Blocked       {PUBLIC_API} : bool; (* [R] section 2 blocked *)
    apiSection2Service       {PUBLIC_API} : bool; (* [R] section 2 service mode *)
    apiSection2Ready         {PUBLIC_API} : bool; (* [R] section 2 ready / disarmed *)
    apiSection2ArmedPart     {PUBLIC_API} : bool; (* [R] section 2 partially armed *)
    apiSection2Armed         {PUBLIC_API} : bool; (* [R] section 2 fully armed *)
    apiSection2Maintenance   {PUBLIC_API} : bool; (* [R] section 2 maintenance mode *)
    apiSection2IntWarning    {PUBLIC_API} : bool; (* [R] section 2 internal warning *)
    apiSection2ExtWarning    {PUBLIC_API} : bool; (* [R] section 2 external warning *)
    apiSection2FireAlarm     {PUBLIC_API} : bool; (* [R] section 2 fire alarm *)
    apiSection2IntruderAlarm {PUBLIC_API} : bool; (* [R] section 2 intruder alarm *)
    apiSection2PanicAlarm    {PUBLIC_API} : bool; (* [R] section 2 panic alarm *)
    apiSection2FloodAlarm    {PUBLIC_API} : bool; (* [R] section 2 flood alarm *)

    apiSection3Off           {PUBLIC_API} : bool; (* [R] section 3 off *)
    apiSection3Blocked       {PUBLIC_API} : bool; (* [R] section 3 blocked *)
    apiSection3Service       {PUBLIC_API} : bool; (* [R] section 3 service mode *)
    apiSection3Ready         {PUBLIC_API} : bool; (* [R] section 3 ready / disarmed *)
    apiSection3ArmedPart     {PUBLIC_API} : bool; (* [R] section 3 partially armed *)
    apiSection3Armed         {PUBLIC_API} : bool; (* [R] section 3 fully armed *)
    apiSection3Maintenance   {PUBLIC_API} : bool; (* [R] section 3 maintenance mode *)
    apiSection3IntWarning    {PUBLIC_API} : bool; (* [R] section 3 internal warning *)
    apiSection3ExtWarning    {PUBLIC_API} : bool; (* [R] section 3 external warning *)
    apiSection3FireAlarm     {PUBLIC_API} : bool; (* [R] section 3 fire alarm *)
    apiSection3IntruderAlarm {PUBLIC_API} : bool; (* [R] section 3 intruder alarm *)
    apiSection3PanicAlarm    {PUBLIC_API} : bool; (* [R] section 3 panic alarm *)
    apiSection3FloodAlarm    {PUBLIC_API} : bool; (* [R] section 3 flood alarm *)

    apiSection4Off           {PUBLIC_API} : bool; (* [R] section 4 off *)
    apiSection4Blocked       {PUBLIC_API} : bool; (* [R] section 4 blocked *)
    apiSection4Service       {PUBLIC_API} : bool; (* [R] section 4 service mode *)
    apiSection4Ready         {PUBLIC_API} : bool; (* [R] section 4 ready / disarmed *)
    apiSection4ArmedPart     {PUBLIC_API} : bool; (* [R] section 4 partially armed *)
    apiSection4Armed         {PUBLIC_API} : bool; (* [R] section 4 fully armed *)
    apiSection4Maintenance   {PUBLIC_API} : bool; (* [R] section 4 maintenance mode *)
    apiSection4IntWarning    {PUBLIC_API} : bool; (* [R] section 4 internal warning *)
    apiSection4ExtWarning    {PUBLIC_API} : bool; (* [R] section 4 external warning *)
    apiSection4FireAlarm     {PUBLIC_API} : bool; (* [R] section 4 fire alarm *)
    apiSection4IntruderAlarm {PUBLIC_API} : bool; (* [R] section 4 intruder alarm *)
    apiSection4PanicAlarm    {PUBLIC_API} : bool; (* [R] section 4 panic alarm *)
    apiSection4FloodAlarm    {PUBLIC_API} : bool; (* [R] section 4 flood alarm *)

    apiSection5Off           {PUBLIC_API} : bool; (* [R] section 5 off *)
    apiSection5Blocked       {PUBLIC_API} : bool; (* [R] section 5 blocked *)
    apiSection5Service       {PUBLIC_API} : bool; (* [R] section 5 service mode *)
    apiSection5Ready         {PUBLIC_API} : bool; (* [R] section 5 ready / disarmed *)
    apiSection5ArmedPart     {PUBLIC_API} : bool; (* [R] section 5 partially armed *)
    apiSection5Armed         {PUBLIC_API} : bool; (* [R] section 5 fully armed *)
    apiSection5Maintenance   {PUBLIC_API} : bool; (* [R] section 5 maintenance mode *)
    apiSection5IntWarning    {PUBLIC_API} : bool; (* [R] section 5 internal warning *)
    apiSection5ExtWarning    {PUBLIC_API} : bool; (* [R] section 5 external warning *)
    apiSection5FireAlarm     {PUBLIC_API} : bool; (* [R] section 5 fire alarm *)
    apiSection5IntruderAlarm {PUBLIC_API} : bool; (* [R] section 5 intruder alarm *)
    apiSection5PanicAlarm    {PUBLIC_API} : bool; (* [R] section 5 panic alarm *)
    apiSection5FloodAlarm    {PUBLIC_API} : bool; (* [R] section 5 flood alarm *)

    apiPerf1Name             {PUBLIC_API} : string [32] := '';     (* [R] HA name for peripheral 1 *)
    apiPerf1Class            {PUBLIC_API} : string [16] := 'door'; (* [R] HA class for peripheral 1 *)
    apiPerf1Enabled          {PUBLIC_API} : bool := false;         (* [R] TRUE when perf1Idx > 0 *)
    apiPerf1Open             {PUBLIC_API} : bool := false;         (* [R] live state of peripheral 1 *)

    apiPerf2Name             {PUBLIC_API} : string [32] := '';     (* [R] HA name for peripheral 2 *)
    apiPerf2Class            {PUBLIC_API} : string [16] := 'door'; (* [R] HA class for peripheral 2 *)
    apiPerf2Enabled          {PUBLIC_API} : bool := false;         (* [R] TRUE when perf2Idx > 0 *)
    apiPerf2Open             {PUBLIC_API} : bool := false;         (* [R] live state of peripheral 2 *)

    apiPerf3Name             {PUBLIC_API} : string [32] := '';     (* [R] HA name for peripheral 3 *)
    apiPerf3Class            {PUBLIC_API} : string [16] := 'door'; (* [R] HA class for peripheral 3 *)
    apiPerf3Enabled          {PUBLIC_API} : bool := false;         (* [R] TRUE when perf3Idx > 0 *)
    apiPerf3Open             {PUBLIC_API} : bool := false;         (* [R] live state of peripheral 3 *)

    apiPerf4Name             {PUBLIC_API} : string [32] := '';     (* [R] HA name for peripheral 4 *)
    apiPerf4Class            {PUBLIC_API} : string [16] := 'door'; (* [R] HA class for peripheral 4 *)
    apiPerf4Enabled          {PUBLIC_API} : bool := false;         (* [R] TRUE when perf4Idx > 0 *)
    apiPerf4Open             {PUBLIC_API} : bool := false;         (* [R] live state of peripheral 4 *)

    apiPerf5Name             {PUBLIC_API} : string [32] := '';     (* [R] HA name for peripheral 5 *)
    apiPerf5Class            {PUBLIC_API} : string [16] := 'door'; (* [R] HA class for peripheral 5 *)
    apiPerf5Enabled          {PUBLIC_API} : bool := false;         (* [R] TRUE when perf5Idx > 0 *)
    apiPerf5Open             {PUBLIC_API} : bool := false;         (* [R] live state of peripheral 5 *)

    _jabData      : T_JAB107_SYSTEM_DATA;
    _jab107       : fbJablotron107;
    _init         : bool := false;
    _lastUserCode : string [8] := '';
    _lastErr      : string [80] := '';
  END_VAR
  VAR_TEMP
    _i : int;
  END_VAR

  (* Publish HA metadata *)
  apiName := name;
  apiArea := area;

  apiSection1Name    := section1Name;
  apiSection2Name    := section2Name;
  apiSection3Name    := section3Name;
  apiSection4Name    := section4Name;
  apiSection5Name    := section5Name;
  apiSection1Enabled := section1Enabled;
  apiSection2Enabled := section2Enabled;
  apiSection3Enabled := section3Enabled;
  apiSection4Enabled := section4Enabled;
  apiSection5Enabled := section5Enabled;

  apiPG1Name    := PG1Name;
  apiPG2Name    := PG2Name;
  apiPG3Name    := PG3Name;
  apiPG4Name    := PG4Name;
  apiPG5Name    := PG5Name;
  apiPG6Name    := PG6Name;
  apiPG7Name    := PG7Name;
  apiPG1Enabled := PG1Enabled;
  apiPG2Enabled := PG2Enabled;
  apiPG3Enabled := PG3Enabled;
  apiPG4Enabled := PG4Enabled;
  apiPG5Enabled := PG5Enabled;
  apiPG6Enabled := PG6Enabled;
  apiPG7Enabled := PG7Enabled;

  apiPerf1Name    := perf1Name;
  apiPerf1Class   := perf1Class;
  apiPerf1Enabled := (perf1Idx > 0) AND (perf1Idx <= 239);
  apiPerf2Name    := perf2Name;
  apiPerf2Class   := perf2Class;
  apiPerf2Enabled := (perf2Idx > 0) AND (perf2Idx <= 239);
  apiPerf3Name    := perf3Name;
  apiPerf3Class   := perf3Class;
  apiPerf3Enabled := (perf3Idx > 0) AND (perf3Idx <= 239);
  apiPerf4Name    := perf4Name;
  apiPerf4Class   := perf4Class;
  apiPerf4Enabled := (perf4Idx > 0) AND (perf4Idx <= 239);
  apiPerf5Name    := perf5Name;
  apiPerf5Class   := perf5Class;
  apiPerf5Enabled := (perf5Idx > 0) AND (perf5Idx <= 239);

  (* Sync userCode on startup or whenever changed *)
  IF (NOT _init) OR (_lastUserCode <> userCode) THEN
    FOR _i := 1 TO 5 DO
      _jabData.section[_i].control.userCode := userCode;
    END_FOR;
    _jabData.pgm.userCode := userCode;
    _lastUserCode := userCode;
    _init := true;
  END_IF;

  (* Gate PG & section commands on active RS-485 link so commands issued during an outage
     cannot queue inside _jabData and execute unexpectedly when the bus reconnects *)
  IF _jab107.com_ok THEN
    (* PG commands *)
    IF PG1On OR apiPG1On THEN _jabData.pgm.pg[1].turnOn  := true; END_IF;
    IF PG1Off OR apiPG1Off THEN _jabData.pgm.pg[1].turnOff := true; END_IF;
    IF PG2On OR apiPG2On THEN _jabData.pgm.pg[2].turnOn  := true; END_IF;
    IF PG2Off OR apiPG2Off THEN _jabData.pgm.pg[2].turnOff := true; END_IF;
    IF PG3On OR apiPG3On THEN _jabData.pgm.pg[3].turnOn  := true; END_IF;
    IF PG3Off OR apiPG3Off THEN _jabData.pgm.pg[3].turnOff := true; END_IF;
    IF PG4On OR apiPG4On THEN _jabData.pgm.pg[4].turnOn  := true; END_IF;
    IF PG4Off OR apiPG4Off THEN _jabData.pgm.pg[4].turnOff := true; END_IF;
    IF PG5On OR apiPG5On THEN _jabData.pgm.pg[5].turnOn  := true; END_IF;
    IF PG5Off OR apiPG5Off THEN _jabData.pgm.pg[5].turnOff := true; END_IF;
    IF PG6On OR apiPG6On THEN _jabData.pgm.pg[6].turnOn  := true; END_IF;
    IF PG6Off OR apiPG6Off THEN _jabData.pgm.pg[6].turnOff := true; END_IF;
    IF PG7On OR apiPG7On THEN _jabData.pgm.pg[7].turnOn  := true; END_IF;
    IF PG7Off OR apiPG7Off THEN _jabData.pgm.pg[7].turnOff := true; END_IF;

    (* Section commands: Arm Away (set), Arm Home (setp), Disarm (unset) *)
    IF section1Arm OR apiSection1Arm THEN _jabData.section[1].control.set := true; END_IF;
    IF section1ArmPart OR apiSection1ArmPart THEN _jabData.section[1].control.setp := true; END_IF;
    IF section1Disarm OR apiSection1Disarm THEN _jabData.section[1].control.unset := true; END_IF;

    IF section2Arm OR apiSection2Arm THEN _jabData.section[2].control.set := true; END_IF;
    IF section2ArmPart OR apiSection2ArmPart THEN _jabData.section[2].control.setp := true; END_IF;
    IF section2Disarm OR apiSection2Disarm THEN _jabData.section[2].control.unset := true; END_IF;

    IF section3Arm OR apiSection3Arm THEN _jabData.section[3].control.set := true; END_IF;
    IF section3ArmPart OR apiSection3ArmPart THEN _jabData.section[3].control.setp := true; END_IF;
    IF section3Disarm OR apiSection3Disarm THEN _jabData.section[3].control.unset := true; END_IF;

    IF section4Arm OR apiSection4Arm THEN _jabData.section[4].control.set := true; END_IF;
    IF section4ArmPart OR apiSection4ArmPart THEN _jabData.section[4].control.setp := true; END_IF;
    IF section4Disarm OR apiSection4Disarm THEN _jabData.section[4].control.unset := true; END_IF;

    IF section5Arm OR apiSection5Arm THEN _jabData.section[5].control.set := true; END_IF;
    IF section5ArmPart OR apiSection5ArmPart THEN _jabData.section[5].control.setp := true; END_IF;
    IF section5Disarm OR apiSection5Disarm THEN _jabData.section[5].control.unset := true; END_IF;
  END_IF;

  (* Communicate with Jablotron JA-107K panel *)
  _jab107(
    chan_code       := channelCode,
    jab_system_data := _jabData
  );

  comOk      := _jab107.com_ok;
  commErr    := _jab107.err;
  apiComOk   := comOk;
  apiCommErr := commErr;

  IF _jab107.com_ok THEN
    _lastErr := '';

    FOR _i := 0 TO 239 DO
      prfState[_i] := _jabData.prf.state[_i];
    END_FOR;

    PG1Status := _jabData.pgm.pg[1].state;
    PG2Status := _jabData.pgm.pg[2].state;
    PG3Status := _jabData.pgm.pg[3].state;
    PG4Status := _jabData.pgm.pg[4].state;
    PG5Status := _jabData.pgm.pg[5].state;
    PG6Status := _jabData.pgm.pg[6].state;
    PG7Status := _jabData.pgm.pg[7].state;

    apiPG1Status := PG1Status;
    apiPG2Status := PG2Status;
    apiPG3Status := PG3Status;
    apiPG4Status := PG4Status;
    apiPG5Status := PG5Status;
    apiPG6Status := PG6Status;
    apiPG7Status := PG7Status;

    section1Off           := _jabData.section[1].state.off;
    section1Blocked       := _jabData.section[1].state.blocked;
    section1Service       := _jabData.section[1].state.service;
    section1Ready         := _jabData.section[1].state.ready;
    section1ArmedPart     := _jabData.section[1].state.armed_part;
    section1Armed         := _jabData.section[1].state.armed;
    section1Maintenance   := _jabData.section[1].state.maintenance;
    section1IntWarning    := _jabData.section[1].flag.internal_warning;
    section1ExtWarning    := _jabData.section[1].flag.external_warning;
    section1FireAlarm     := _jabData.section[1].flag.fire_alarm;
    section1IntruderAlarm := _jabData.section[1].flag.intruder_alarm;
    section1PanicAlarm    := _jabData.section[1].flag.panic_alarm;

    apiSection1Off           := section1Off;
    apiSection1Blocked       := section1Blocked;
    apiSection1Service       := section1Service;
    apiSection1Ready         := section1Ready;
    apiSection1ArmedPart     := section1ArmedPart;
    apiSection1Armed         := section1Armed;
    apiSection1Maintenance   := section1Maintenance;
    apiSection1IntWarning    := section1IntWarning;
    apiSection1ExtWarning    := section1ExtWarning;
    apiSection1FireAlarm     := section1FireAlarm;
    apiSection1IntruderAlarm := section1IntruderAlarm;
    apiSection1PanicAlarm    := section1PanicAlarm;

    section2Off           := _jabData.section[2].state.off;
    section2Blocked       := _jabData.section[2].state.blocked;
    section2Service       := _jabData.section[2].state.service;
    section2Ready         := _jabData.section[2].state.ready;
    section2ArmedPart     := _jabData.section[2].state.armed_part;
    section2Armed         := _jabData.section[2].state.armed;
    section2Maintenance   := _jabData.section[2].state.maintenance;
    section2IntWarning    := _jabData.section[2].flag.internal_warning;
    section2ExtWarning    := _jabData.section[2].flag.external_warning;
    section2FireAlarm     := _jabData.section[2].flag.fire_alarm;
    section2IntruderAlarm := _jabData.section[2].flag.intruder_alarm;
    section2PanicAlarm    := _jabData.section[2].flag.panic_alarm;

    apiSection2Off           := section2Off;
    apiSection2Blocked       := section2Blocked;
    apiSection2Service       := section2Service;
    apiSection2Ready         := section2Ready;
    apiSection2ArmedPart     := section2ArmedPart;
    apiSection2Armed         := section2Armed;
    apiSection2Maintenance   := section2Maintenance;
    apiSection2IntWarning    := section2IntWarning;
    apiSection2ExtWarning    := section2ExtWarning;
    apiSection2FireAlarm     := section2FireAlarm;
    apiSection2IntruderAlarm := section2IntruderAlarm;
    apiSection2PanicAlarm    := section2PanicAlarm;

    section3Off           := _jabData.section[3].state.off;
    section3Blocked       := _jabData.section[3].state.blocked;
    section3Service       := _jabData.section[3].state.service;
    section3Ready         := _jabData.section[3].state.ready;
    section3ArmedPart     := _jabData.section[3].state.armed_part;
    section3Armed         := _jabData.section[3].state.armed;
    section3Maintenance   := _jabData.section[3].state.maintenance;
    section3IntWarning    := _jabData.section[3].flag.internal_warning;
    section3ExtWarning    := _jabData.section[3].flag.external_warning;
    section3FireAlarm     := _jabData.section[3].flag.fire_alarm;
    section3IntruderAlarm := _jabData.section[3].flag.intruder_alarm;
    section3PanicAlarm    := _jabData.section[3].flag.panic_alarm;

    apiSection3Off           := section3Off;
    apiSection3Blocked       := section3Blocked;
    apiSection3Service       := section3Service;
    apiSection3Ready         := section3Ready;
    apiSection3ArmedPart     := section3ArmedPart;
    apiSection3Armed         := section3Armed;
    apiSection3Maintenance   := section3Maintenance;
    apiSection3IntWarning    := section3IntWarning;
    apiSection3ExtWarning    := section3ExtWarning;
    apiSection3FireAlarm     := section3FireAlarm;
    apiSection3IntruderAlarm := section3IntruderAlarm;
    apiSection3PanicAlarm    := section3PanicAlarm;

    section4Off           := _jabData.section[4].state.off;
    section4Blocked       := _jabData.section[4].state.blocked;
    section4Service       := _jabData.section[4].state.service;
    section4Ready         := _jabData.section[4].state.ready;
    section4ArmedPart     := _jabData.section[4].state.armed_part;
    section4Armed         := _jabData.section[4].state.armed;
    section4Maintenance   := _jabData.section[4].state.maintenance;
    section4IntWarning    := _jabData.section[4].flag.internal_warning;
    section4ExtWarning    := _jabData.section[4].flag.external_warning;
    section4FireAlarm     := _jabData.section[4].flag.fire_alarm;
    section4IntruderAlarm := _jabData.section[4].flag.intruder_alarm;
    section4PanicAlarm    := _jabData.section[4].flag.panic_alarm;

    apiSection4Off           := section4Off;
    apiSection4Blocked       := section4Blocked;
    apiSection4Service       := section4Service;
    apiSection4Ready         := section4Ready;
    apiSection4ArmedPart     := section4ArmedPart;
    apiSection4Armed         := section4Armed;
    apiSection4Maintenance   := section4Maintenance;
    apiSection4IntWarning    := section4IntWarning;
    apiSection4ExtWarning    := section4ExtWarning;
    apiSection4FireAlarm     := section4FireAlarm;
    apiSection4IntruderAlarm := section4IntruderAlarm;
    apiSection4PanicAlarm    := section4PanicAlarm;

    section5Off           := _jabData.section[5].state.off;
    section5Blocked       := _jabData.section[5].state.blocked;
    section5Service       := _jabData.section[5].state.service;
    section5Ready         := _jabData.section[5].state.ready;
    section5ArmedPart     := _jabData.section[5].state.armed_part;
    section5Armed         := _jabData.section[5].state.armed;
    section5Maintenance   := _jabData.section[5].state.maintenance;
    section5IntWarning    := _jabData.section[5].flag.internal_warning;
    section5ExtWarning    := _jabData.section[5].flag.external_warning;
    section5FireAlarm     := _jabData.section[5].flag.fire_alarm;
    section5IntruderAlarm := _jabData.section[5].flag.intruder_alarm;
    section5PanicAlarm    := _jabData.section[5].flag.panic_alarm;

    apiSection5Off           := section5Off;
    apiSection5Blocked       := section5Blocked;
    apiSection5Service       := section5Service;
    apiSection5Ready         := section5Ready;
    apiSection5ArmedPart     := section5ArmedPart;
    apiSection5Armed         := section5Armed;
    apiSection5Maintenance   := section5Maintenance;
    apiSection5IntWarning    := section5IntWarning;
    apiSection5ExtWarning    := section5ExtWarning;
    apiSection5FireAlarm     := section5FireAlarm;
    apiSection5IntruderAlarm := section5IntruderAlarm;
    apiSection5PanicAlarm    := section5PanicAlarm;

    IF (perf1Idx > 0) AND (perf1Idx <= 239) THEN
      perf1Open := _jabData.prf.state[perf1Idx];
    ELSE
      perf1Open := false;
    END_IF;
    apiPerf1Open := perf1Open;

    IF (perf2Idx > 0) AND (perf2Idx <= 239) THEN
      perf2Open := _jabData.prf.state[perf2Idx];
    ELSE
      perf2Open := false;
    END_IF;
    apiPerf2Open := perf2Open;

    IF (perf3Idx > 0) AND (perf3Idx <= 239) THEN
      perf3Open := _jabData.prf.state[perf3Idx];
    ELSE
      perf3Open := false;
    END_IF;
    apiPerf3Open := perf3Open;

    IF (perf4Idx > 0) AND (perf4Idx <= 239) THEN
      perf4Open := _jabData.prf.state[perf4Idx];
    ELSE
      perf4Open := false;
    END_IF;
    apiPerf4Open := perf4Open;

    IF (perf5Idx > 0) AND (perf5Idx <= 239) THEN
      perf5Open := _jabData.prf.state[perf5Idx];
    ELSE
      perf5Open := false;
    END_IF;
    apiPerf5Open := perf5Open;
  ELSE
    _lastErr := _jab107.err_txt;
  END_IF;

  (* Local PLC flood inputs update continuously even if the Jablotron RS-485 bus is offline *)
  section1FloodAlarm    := section1FloodIn;
  apiSection1FloodAlarm := section1FloodAlarm;
  section2FloodAlarm    := section2FloodIn;
  apiSection2FloodAlarm := section2FloodAlarm;
  section3FloodAlarm    := section3FloodIn;
  apiSection3FloodAlarm := section3FloodAlarm;
  section4FloodAlarm    := section4FloodIn;
  apiSection4FloodAlarm := section4FloodAlarm;
  section5FloodAlarm    := section5FloodIn;
  apiSection5FloodAlarm := section5FloodAlarm;

  errTxt := _lastErr;

  (* Reset self-clearing API pulse commands *)
  apiPG1On  := false;
  apiPG1Off := false;
  apiPG2On  := false;
  apiPG2Off := false;
  apiPG3On  := false;
  apiPG3Off := false;
  apiPG4On  := false;
  apiPG4Off := false;
  apiPG5On  := false;
  apiPG5Off := false;
  apiPG6On  := false;
  apiPG6Off := false;
  apiPG7On  := false;
  apiPG7Off := false;

  apiSection1Arm     := false;
  apiSection1ArmPart := false;
  apiSection1Disarm  := false;
  apiSection2Arm     := false;
  apiSection2ArmPart := false;
  apiSection2Disarm  := false;
  apiSection3Arm     := false;
  apiSection3ArmPart := false;
  apiSection3Disarm  := false;
  apiSection4Arm     := false;
  apiSection4ArmPart := false;
  apiSection4Disarm  := false;
  apiSection5Arm     := false;
  apiSection5ArmPart := false;
  apiSection5Disarm  := false;

END_FUNCTION_BLOCK
