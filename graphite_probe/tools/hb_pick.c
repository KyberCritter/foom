/*
 * hb_pick: tiny HarfBuzz shaper-selection probe for the Graphite Tick Probe.
 *
 * Built only in the temporary toolchain against a HarfBuzz 12.1.0 static
 * library compiled WITH Graphite2 (and without CoreText). It is not checked
 * in as a binary.
 *
 * Usage:
 *   hb_pick FONT TEXT SHAPER [feature...]
 *   hb_pick --list-shapers
 *
 * SHAPER is "graphite2", "ot", or "auto". "auto" passes NULL to
 * hb_shape_full so HarfBuzz chooses its own shaper order. Features use
 * HarfBuzz syntax such as "calc=off" or "calt=0".
 *
 * Output is one JSON object with the requested shaper, glyph IDs/names,
 * clusters, advances, offsets and total advance width (font units).
 */

#include "hb.h"
#include "hb-ot.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void json_string(const char *s) {
    putchar('"');
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"' || c == '\\') {
            putchar('\\');
            putchar(c);
        } else if (c < 0x20) {
            printf("\\u%04x", c);
        } else {
            putchar(c);
        }
    }
    putchar('"');
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "--list-shapers") == 0) {
        const char **shapers = hb_shape_list_shapers();
        putchar('[');
        for (int i = 0; shapers[i]; i++) {
            if (i) putchar(',');
            json_string(shapers[i]);
        }
        printf("]\n");
        return 0;
    }
    if (argc < 4) {
        fprintf(stderr, "usage: %s FONT TEXT SHAPER [features...]\n", argv[0]);
        return 2;
    }

    const char *font_path = argv[1];
    const char *text = argv[2];
    const char *shaper = argv[3];

    hb_blob_t *blob = hb_blob_create_from_file(font_path);
    if (!blob || hb_blob_get_length(blob) == 0) {
        fprintf(stderr, "cannot read font: %s\n", font_path);
        return 2;
    }
    hb_face_t *face = hb_face_create(blob, 0);
    hb_font_t *font = hb_font_create(face);
    unsigned upem = hb_face_get_upem(face);
    hb_font_set_scale(font, (int)upem, (int)upem);

    hb_buffer_t *buffer = hb_buffer_create();
    hb_buffer_add_utf8(buffer, text, -1, 0, -1);
    hb_buffer_set_direction(buffer, HB_DIRECTION_LTR);
    hb_buffer_set_script(buffer, HB_SCRIPT_LATIN);
    hb_buffer_set_language(buffer, hb_language_from_string("en", -1));

    hb_feature_t features[16];
    unsigned feature_count = 0;
    for (int i = 4; i < argc && feature_count < 16; i++) {
        if (hb_feature_from_string(argv[i], -1, &features[feature_count])) {
            feature_count++;
        }
    }

    const char *shapers[2] = {shaper, NULL};
    hb_bool_t shaped;
    if (strcmp(shaper, "auto") == 0) {
        hb_shape(font, buffer, features, feature_count);
        shaped = 1;
    } else {
        shaped = hb_shape_full(font, buffer, features, feature_count, shapers);
    }

    unsigned count = hb_buffer_get_length(buffer);
    hb_glyph_info_t *infos = hb_buffer_get_glyph_infos(buffer, NULL);
    hb_glyph_position_t *positions = hb_buffer_get_glyph_positions(buffer, NULL);

    long width = 0;
    printf("{\"requested_shaper\":");
    json_string(shaper);
    printf(",\"shaped\":%s,\"hb_version\":", shaped ? "true" : "false");
    json_string(hb_version_string());
    printf(",\"upem\":%u,\"glyphs\":[", upem);
    for (unsigned i = 0; i < count; i++) {
        char name[128];
        name[0] = '\0';
        hb_font_get_glyph_name(font, infos[i].codepoint, name, sizeof(name));
        if (i) putchar(',');
        printf("{\"gid\":%u,\"name\":", infos[i].codepoint);
        json_string(name);
        printf(
            ",\"cluster\":%u,\"advance\":%d,\"x_offset\":%d,\"y_offset\":%d}",
            infos[i].cluster,
            positions[i].x_advance,
            positions[i].x_offset,
            positions[i].y_offset
        );
        width += positions[i].x_advance;
    }
    printf("],\"width\":%ld}\n", width);

    hb_buffer_destroy(buffer);
    hb_font_destroy(font);
    hb_face_destroy(face);
    hb_blob_destroy(blob);
    return shaped ? 0 : 1;
}
