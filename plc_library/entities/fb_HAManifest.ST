(* Password-protected, unlimited-size TecoApi.pub manifest server for Home Assistant.
   Overcomes the CP-2000 GetList empty-response limit WITHOUT copying TecoApi.pub
   into the unauthenticated WWW/ folder:
   - Reads TecoApi.pub directly from internal PLC flash using Mosaic FileLib
     (FileOpen, FileSize, FileSetPos, FileRead, FileClose, GetLastErr).
   - Serves the file in 3,840-byte pure-ASCII pages (16 x STRING[240]) over normal
     authenticated TecoApi PutObject / GetObject (Basic or Digest auth).
   - Supports unlimited objects / file size (up to 65,534 pages = 251 MB).
   - Zero continuous overhead: file is opened, read for 1 page, and closed immediately
     only on PLC startup or when HA writes a new apiReqPage index.

   Requires Mosaic library: FileLib (already included in standard Mosaic installations).

   Usage in prgMain.ST (recommended instance name: haManifest):
     VAR
       haManifest : fb_HAManifest;
     END_VAR
     haManifest(); -- auto-discovered by Home Assistant as Main.haManifest *)

FUNCTION_BLOCK fb_HAManifest
  VAR_INPUT
    fileName : string [80] := 'TecoApi.pub'; (* path to TecoApi.pub in PLC flash; auto-tries /TecoApi.pub, //TecoApi.pub, TECOAPI.PUB *)
    reload   : bool R_EDGE;                  (* optional rising edge to re-read file metadata and page 0 *)
  END_VAR
  VAR_OUTPUT
    ready       : bool;  (* TRUE once TecoApi.pub was read and page 0 is loaded *)
    error       : bool;  (* TRUE if TecoApi.pub could not be opened or is empty *)
    lastErr     : udint; (* last FileLib error code from GetLastErr; 0 = OK *)
    pubFileSize : udint; (* total TecoApi.pub file size in bytes *)
    totalPages  : uint;  (* total number of 3,840-byte pages *)
    loadedPage  : uint;  (* page index currently loaded in apiChunks; 65535 = none *)
  END_VAR
  VAR_IN_OUT
  END_VAR
  VAR
    apiType       {PUBLIC_API} : string [16] := 'manifest';     (* [R] identifies manifest block to HA *)
    apiFileSize   {PUBLIC_API} : udint;                         (* [R] total TecoApi.pub bytes *)
    apiPageSize   {PUBLIC_API} : uint := 3840;                  (* [R] bytes per page (16 x 240) *)
    apiTotalPages {PUBLIC_API} : uint;                          (* [R] total pages available *)
    apiReqPage    {PUBLIC_API} : uint := 0;                     (* [R/W] page index requested by HA *)
    apiLoadedPage {PUBLIC_API} : uint := 65535;                 (* [R] page index currently in apiChunks *)
    apiError      {PUBLIC_API} : bool := false;                 (* [R] TRUE if TecoApi.pub could not be opened *)
    apiLastErr    {PUBLIC_API} : udint := 0;                    (* [R] last FileLib error code; 0 = OK *)
    apiReload     {PUBLIC_API} : bool := false;                 (* [Pulse W] re-read file metadata and page 0 *)
    apiChunks     {PUBLIC_API} : ARRAY [0..15] OF string [240]; (* [R] pure-ASCII file slice; '|' = LF *)

    _filePath     : string [80];
    _initialized  : bool := false;
    _loadedPage   : uint := 65535;
    _fileSize     : udint := 0;
    _totalPages   : uint := 0;
    _lastErr      : udint := 0;
    _ready        : bool := false;
    _error        : bool := false;
  END_VAR
  VAR_TEMP
    _needLoad    : bool;
    _targetPage  : uint;
    _h           : HANDLE;
    _sz          : udint;
    _pages       : udint;
    _pageOffset  : udint;
    _chunkOffset : udint;
    _rem         : udint;
    _toRead      : udint;
    _got         : udint;
    _pByte       : PTR_TO byte;
    _ch          : byte;
    _c           : int;
    _k           : int;
    _eof         : bool;
    _closeOk     : bool;
  END_VAR

  _needLoad := (NOT _initialized) OR reload OR apiReload OR (_ready AND (apiReqPage <> _loadedPage));

  IF _needLoad THEN
    IF (NOT _initialized) OR reload OR apiReload THEN
      apiReqPage := 0;
      _loadedPage := 65535;
    END_IF;

    _filePath := fileName;
    _h := FileOpen(fileName := _filePath, mode := F_READ);
    IF (_h = INVALID_HANDLE_VALUE) AND (fileName = 'TecoApi.pub') THEN
      _filePath := '/TecoApi.pub';
      _h := FileOpen(fileName := _filePath, mode := F_READ);
    END_IF;
    IF (_h = INVALID_HANDLE_VALUE) AND (fileName = 'TecoApi.pub') THEN
      _filePath := '//TecoApi.pub';
      _h := FileOpen(fileName := _filePath, mode := F_READ);
    END_IF;
    IF (_h = INVALID_HANDLE_VALUE) AND (fileName = 'TecoApi.pub') THEN
      _filePath := 'TECOAPI.PUB';
      _h := FileOpen(fileName := _filePath, mode := F_READ);
    END_IF;
    IF (_h = INVALID_HANDLE_VALUE) AND (fileName = 'TecoApi.pub') THEN
      _filePath := '/TECOAPI.PUB';
      _h := FileOpen(fileName := _filePath, mode := F_READ);
    END_IF;

    IF _h <> INVALID_HANDLE_VALUE THEN
      _sz := FileSize(hFile := _h);
      IF (_sz = UNKNOWN_SIZE) OR (_sz = 0) THEN
        _lastErr := GetLastErr();
        _fileSize := 0;
        _totalPages := 0;
        _loadedPage := 65535;
        _ready := false;
        _error := true;
        FOR _c := 0 TO 15 DO
          apiChunks[_c] := '';
        END_FOR;
      ELSE
        _fileSize := _sz;
        _pages := (_sz + 3839) / 3840;
        IF _pages > 65534 THEN
          _pages := 65534;
        END_IF;
        _totalPages := UDINT_TO_UINT(_pages);

        IF apiReqPage >= _totalPages THEN
          _targetPage := _totalPages - 1;
        ELSE
          _targetPage := apiReqPage;
        END_IF;

        _pageOffset := UINT_TO_UDINT(_targetPage) * 3840;
        IF FileSetPos(hFile := _h, offset := _pageOffset) THEN
          _eof := false;
          FOR _c := 0 TO 15 DO
            _chunkOffset := _pageOffset + (INT_TO_UDINT(_c) * 240);
            IF (NOT _eof) AND (_chunkOffset < _sz) THEN
              _rem := _sz - _chunkOffset;
              IF _rem > 240 THEN
                _toRead := 240;
              ELSE
                _toRead := _rem;
              END_IF;

              _got := FileRead(hFile := _h, adrBuf := PTR_TO_UDINT(ADR(apiChunks[_c])), size := _toRead);
              IF _got > 240 THEN
                _got := 240;
              END_IF;

              _pByte := ADR(apiChunks[_c]);
              IF _got > 0 THEN
                FOR _k := 0 TO (UDINT_TO_INT(_got) - 1) DO
                  _ch := _pByte^;
                  IF _ch = 16#0A THEN
                    _pByte^ := 16#7C; (* LF -> '|' ASCII line separator *)
                  ELSIF (_ch < 32) OR (_ch >= 127) OR (_ch = 16#22) OR (_ch = 16#5C) THEN
                    _pByte^ := 16#20; (* CR, control, quotes, backslash, non-ASCII -> space *)
                  END_IF;
                  _pByte := _pByte + 1;
                END_FOR;
              END_IF;

              (* Null-terminate STRING[240] cleanly at index _got *)
              _pByte^ := 0;

              IF _got < _toRead THEN
                _eof := true;
              END_IF;
            ELSE
              apiChunks[_c] := '';
            END_IF;
          END_FOR;

          _loadedPage := _targetPage;
          apiReqPage := _targetPage;
          _lastErr := 0;
          _ready := true;
          _error := false;
        ELSE
          _lastErr := GetLastErr();
          _loadedPage := 65535;
          _ready := false;
          _error := true;
        END_IF;
      END_IF;

      _closeOk := FileClose(hFile := _h);
    ELSE
      _lastErr := GetLastErr();
      _fileSize := 0;
      _totalPages := 0;
      _loadedPage := 65535;
      _ready := false;
      _error := true;
      FOR _c := 0 TO 15 DO
        apiChunks[_c] := '';
      END_FOR;
    END_IF;

    _initialized := true;
  END_IF;

  ready       := _ready;
  error       := _error;
  lastErr     := _lastErr;
  pubFileSize := _fileSize;
  totalPages  := _totalPages;
  loadedPage  := _loadedPage;

  apiFileSize := _fileSize;
  apiPageSize := 3840;
  apiTotalPages := _totalPages;
  apiLoadedPage := _loadedPage;
  apiError := _error;
  apiLastErr := _lastErr;
  apiReload := false;

END_FUNCTION_BLOCK
