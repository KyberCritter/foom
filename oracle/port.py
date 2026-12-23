# Copyright (c) 2026 Scott Ratchford. MIT; temporary 64-bit pointer sizing fixes.
import pathlib, sys
p = pathlib.Path(sys.argv[1])
f = p / 'r_data.c'
s = f.read_text()
assert 'void		**columndirectory;' in s
s = s.replace('void		**columndirectory;', 'int columndirectory;')
assert '((int)colormaps + 255)&~0xff' in s
s = s.replace('((int)colormaps + 255)&~0xff', '((unsigned long)colormaps + 255)&~255UL')
for name in ('textures', 'texturecolumnlump', 'texturecolumnofs', 'texturecomposite'):
    old = f'{name} = Z_Malloc (numtextures*4,'
    assert old in s
    s = s.replace(old, f'{name} = Z_Malloc (numtextures*sizeof(*{name}),')
f.write_text(s)
f = p / 'p_setup.c'
s = f.read_text()
assert 'linebuffer = Z_Malloc (total*4,' in s
s = s.replace('R_InitSprites (sprnames);', '{ char *names[NUMSPRITES+1]; memcpy(names, sprnames, sizeof(sprnames)); names[NUMSPRITES] = 0; R_InitSprites(names); }')
s = s.replace('linebuffer = Z_Malloc (total*4,', 'linebuffer = Z_Malloc (total*sizeof(*linebuffer),')
f.write_text(s)

f = p / 'r_draw.c'
s = f.read_text()
assert '( (int)translationtables + 255 )& ~255' in s
s = s.replace('( (int)translationtables + 255 )& ~255', '( (unsigned long)translationtables + 255 )& ~255UL')
f.write_text(s)
