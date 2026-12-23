/* Test driver for upstream FixedMul, not a reimplementation.
 * Copyright 2026 Scott Ratchford; MIT. Linked test object is GPLv2 upstream. */
#include <stdio.h>
#include "m_fixed.h"

int main(void)
{
    int x;
    while (scanf("%d", &x) == 1)
        printf("%d\n", FixedMul(x, 0xe800));
    return ferror(stdin) || ferror(stdout);
}
