// stubs del frontend para snes9x-rr 1.43 sin pantalla, sin sonido, sin Lua (tools/tas/build_s9x143.sh)
#include "snes9x.h"
#include "memmap.h"
#include "display.h"
#include "conffile.h"
#include "s9xlua.h"
#include "luasav.h"
#include "screenshot.h"
#include <stdio.h>
#include <string.h>
static char fnbuf[1024];
void S9xMessage(int, int, const char *m) { if (getenv("S9X_VERBOSE")) fprintf(stderr, "s9x: %s\n", m); }
const char *S9xGetDirectory(enum s9x_getdirtype) { return "."; }
const char *S9xGetFilename(const char *e, enum s9x_getdirtype) { snprintf(fnbuf, sizeof fnbuf, "/tmp/s9x143%s", e); return fnbuf; }
const char *S9xGetFilenameInc(const char *e, enum s9x_getdirtype t) { return S9xGetFilename(e, t); }
const char *S9xBasename(const char *f) { const char *p = strrchr(f, '/'); return p ? p + 1 : f; }
bool8 S9xOpenSnapshotFile(const char *, bool8, STREAM *) { return FALSE; }
void S9xCloseSnapshotFile(STREAM) {}
void S9xExit() { exit(0); }
void S9xExtraUsage() {}
void S9xParseArg(char **, int &, int) {}
void S9xParsePortConfig(ConfigFile &, int) {}
extern "C" void S9xGenerateSound() {}
bool8 S9xInitUpdate() { return TRUE; }
void S9xLoadSDD1Data() {}
bool8 S9xOpenSoundDevice(int, bool8, int) { return TRUE; }
uint32 S9xReadJoypad(int) { return 0x80000000; }
bool8 S9xReadMousePosition(int, int &, int &, uint32 &) { return FALSE; }
bool8 S9xReadSuperScopePosition(int &, int &, uint32 &) { return FALSE; }
void S9xSetPalette() {}
void S9xSyncSpeed() {}
extern "C" void S9xTraceCPU() {}
void S9xAutoSaveSRAM() {}
bool8 S9xDoScreenshot(int, int) { return FALSE; }
void JustifierButtons(uint32 &) {}
bool JustifierOffscreen() { return true; }
extern "C" char *osd_GetPackDir() { return (char *)"."; }
void _makepath(char *path, const char *, const char *dir, const char *fname, const char *ext) {
  sprintf(path, "%s%s%s%s%s", dir && *dir ? dir : "", dir && *dir ? "/" : "", fname, ext && *ext ? "." : "", ext ? ext : ""); }
void _splitpath(const char *path, char *drive, char *dir, char *fname, char *ext) {
  *drive = 0; const char *s = strrchr(path, '/'); const char *d = strrchr(path, '.');
  if (s) { strncpy(dir, path, s - path); dir[s - path] = 0; s++; } else { *dir = 0; s = path; }
  if (d && d > s) { strcpy(ext, d + 1); strncpy(fname, s, d - s); fname[d - s] = 0; } else { *ext = 0; strcpy(fname, s); } }
char lua_spc_autosearch_filename[1024];
extern "C" void CallRegisteredLuaFunctions(LuaCallID) {}
extern "C" void CallRegisteredLuaMemHook(unsigned int, int, unsigned int, LuaMemHookType) {}
void CallRegisteredLuaSaveFunctions(int, LuaSaveData &) {}
void CallRegisteredLuaLoadFunctions(int, const LuaSaveData &) {}
void LuaSaveData::ClearRecords() {}
void LuaSaveData::ExportRecords(void *) const {}
void LuaSaveData::ImportRecords(void *) {}
bool8 S9xLuaRerecordCountSkip() { return FALSE; }
extern "C" void S9xLuaClearGui() {}
void S9xLuaEnableGui(bool) {}
void S9xLuaGui(void *, int, int, int, int) {}
