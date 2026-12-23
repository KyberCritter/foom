/* Copyright (c) 2026 Scott Ratchford. MIT.
 * Calls id Software's original GPLv2 P_DamageMobj/P_KillMobj, info.c and
 * P_SetMobjState. Only the spawned dropped clip is replaced with a stub.
 * Null inflictor/source intentionally exclude thrust, targeting and AI. */
#include <stdio.h>
#include <string.h>
#include "doomdef.h"
#include "p_local.h"
#include "info.h"

extern int prndindex;
extern void P_DamageMobj(mobj_t *, mobj_t *, mobj_t *, int);
static mobj_t dropped;
mobj_t *EnemyTestSpawn(fixed_t x, fixed_t y, fixed_t z, mobjtype_t type)
{
    memset(&dropped, 0, sizeof dropped);
    return &dropped;
}
int main(int argc, char **argv)
{
    mobj_t mo;
    int i, damage;
    if (argc != 2) return 2;
    memset(&mo, 0, sizeof mo);
    mo.type = MT_POSSESSED;
    mo.info = &mobjinfo[MT_POSSESSED];
    mo.health = mo.info->spawnhealth;
    mo.flags = mo.info->flags;
    mo.state = &states[mo.info->seestate];
    for (i = 0; argv[1][i]; ++i) {
        char c = argv[1][i];
        if (c == 'r') {
            if (mo.health > 0 && mo.state == &states[mo.info->painstate])
                mo.state = &states[mo.info->seestate];
        } else if (c != '.') {
            int pain = c >= 'A' && c <= 'C';
            if (pain) c += 'a' - 'A';
            if (c < 'a' || c > 'c') return 2;
            damage = 5 * (c - 'a' + 1);
            /* Table indices 1 and 3 are respectively below and above the
             * local actor's pain threshold. Reset is an artificial fixture. */
            prndindex = pain ? 0 : 2;
            P_DamageMobj(&mo, NULL, NULL, damage);
        }
        printf("%d %s\n", mo.health, mo.health <= 0 ? "dead" :
               mo.state == &states[mo.info->painstate] ? "pain" : "living");
    }
    return 0;
}
