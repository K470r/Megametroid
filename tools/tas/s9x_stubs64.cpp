// stubs del frontend para snes9x-rr 1.43 (TASVideos, rama snes9x-143-v17) en 64 bits, sin pantalla, sin sonido, sin Lua
// (tools/tas/build_s9x143.sh)
#include "snes9x.h"
#include "memmap.h"
#include "ppu.h"
#include "display.h"
#include "s9xlua.h"
#include "luasav.h"
#include "movie.h"
#include <stdio.h>
#include <string.h>
#include <unistd.h>
EXTERN_C void CallRegisteredLuaFunctions(LuaCallID) {}
void CallRegisteredLuaLoadFunctions(int, const LuaSaveData&) {}
EXTERN_C void CallRegisteredLuaMemHook(unsigned int, int, unsigned int, LuaMemHookType) {}
void CallRegisteredLuaSaveFunctions(int, LuaSaveData&) {}
void LuaSaveData::ClearRecords() {}
void LuaSaveData::ExportRecords(void*) const {}
void LuaSaveData::ImportRecords(void*) {}
void JustifierButtons(uint32&) {}
bool JustifierOffscreen() { return false; }
void ResetLogger() {}
void S9xAutoSaveSRAM () {}
const char *S9xBasename (const char *f) { const char *p = strrchr(f, '/'); return p ? p + 1 : f; }
void S9xCloseSnapshotFile (STREAM file) { CLOSE_STREAM(file); }
bool8 S9xDoScreenshot(int, int) { return FALSE; }
void S9xExit () { _exit(1); }
STREAM S9xGZOpen (const char* file, const char* mode) { return gzopen(file, mode); }
STREAM S9xGZReopen (int fd, const char* mode) { return gzdopen(fd, mode); }
EXTERN_C void S9xGenerateSound () {}
const char *S9xGetDirectory (enum s9x_getdirtype) { return "."; }
const char *S9xGetFilename (const char *e, enum s9x_getdirtype) { static char b[600]; snprintf(b, sizeof b, "/tmp/s9x143%s", e); return b; }
const char *S9xGetFilenameInc (const char *e, enum s9x_getdirtype t) { return S9xGetFilename(e, t); }
bool8 S9xInitUpdate (void) { return TRUE; }
void S9xLoadSDD1Data () {}
EXTERN_C void S9xLuaClearGui() {}
void S9xLuaEnableGui(bool) {}
void S9xLuaGui(void *, int, int, int, int) {}
int S9xLuaReadJoypad(int) { return 0; }
bool8 S9xLuaRerecordCountSkip() { return FALSE; }
int S9xLuaUsingJoypad(int) { return 0; }
void S9xMessage (int, int, const char *m) { if (getenv("S9X_MSG")) fprintf(stderr, "msg: %s\n", m); }
bool8 S9xOpenSnapshotFile (const char *, bool8, STREAM *) { return FALSE; }
bool8 S9xOpenSoundDevice (int, bool8, int) { return TRUE; }
uint32 S9xReadJoypad (int) { return 0x80000000; }
bool8 S9xReadMousePosition (int, int &, int &, uint32 &) { return FALSE; }
bool8 S9xReadSuperScopePosition (int &, int &, uint32 &) { return FALSE; }
void S9xSetPalette () {}
extern long g_render_next; void S9xSyncSpeed () { IPPU.RenderThisFrame = g_render_next; }
extern "C" void S9xTraceCPU() {}
void _makepath (char *path, const char *, const char *dir, const char *fname, const char *ext) {
  path[0] = 0; if (dir && *dir) { strcat(path, dir); strcat(path, "/"); } strcat(path, fname); if (ext && *ext) { strcat(path, "."); strcat(path, ext); } }
void _splitpath (const char *path, char *drive, char *dir, char *fname, char *ext) {
  *drive = 0; const char *s = strrchr(path, '/'); if (s) { strncpy(dir, path, s - path); dir[s - path] = 0; s++; } else { *dir = 0; s = path; }
  const char *e = strrchr(s, '.'); if (e) { strncpy(fname, s, e - s); fname[e - s] = 0; strcpy(ext, e + 1); } else { strcpy(fname, s); *ext = 0; } }
char lua_spc_autosearch_filename[1] = "";
int dumpstreams = 0;
extern "C" char *osd_GetPackDir() { static char d[2] = "."; return d; }
