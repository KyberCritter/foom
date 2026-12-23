/* Copyright (c) 2026 Scott Ratchford. MIT; platform and unused UI stubs. */
#include <stdlib.h>
#include "doomdef.h"
#include "sounds.h"
#include "i_sound.h"
void I_InitSound(void) {} void I_ShutdownSound(void) {} void I_ShutdownMusic(void) {}
int I_GetSfxLumpNum(sfxinfo_t *s) { return 0; }
int I_StartSound(int a,int b,int c,int d,int e) { return 0; }
void I_StopSound(int a) {} int I_SoundIsPlaying(int a) { return 0; }
void I_PauseSong(int a) {} void I_ResumeSong(int a) {} void I_PlaySong(int a,int b) {}
void I_StopSong(int a) {} void I_UnRegisterSong(int a) {} int I_RegisterSong(void *p) { return 0; }
void I_SetPalette(byte *p) {} void I_ShutdownGraphics(void) {} void I_NetCmd(void) { abort(); }
void M_SaveDefaults(void) {} void M_ScreenShot(void) { abort(); }
int M_ReadFile(char *n, byte **b) { abort(); }
boolean M_WriteFile(char *n, void *p, int l) { abort(); }
void I_SetChannels(void) {} void I_SetMusicVolume(int n) {}
