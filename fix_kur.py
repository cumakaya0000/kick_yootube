"""Fix the broken string literal in kur.py lines 90-93."""
import pathlib

kur = pathlib.Path(__file__).with_name("kur.py")
lines = kur.read_text(encoding="utf-8").splitlines(keepends=True)

# Lines 90-93 (0-indexed 89-92) contain the broken 'kod' string.
# Replace them with a correct multi-line version.
new_kod = [
    '    kod = ("import importlib.metadata as m, sys\\n"\n',
    '           "for a in sys.argv[1:]:\\n"\n',
    '           "    try:\\n"\n',
    '           "        m.version(a)\\n"\n',
    '           "    except Exception:\\n"\n',
    '           "        print(a)")\n',
]

# Find the lines to replace: starts with '    kod = ("import'
start = None
end = None
for i, line in enumerate(lines):
    if '    kod = ("import importlib.metadata' in line:
        start = i
    if start is not None and end is None:
        # Find the closing of the parenthesized string (line ending with ')')
        stripped = line.rstrip()
        if stripped.endswith('")') or stripped.endswith("\\\")" ):
            end = i + 1
            break

if start is not None and end is not None:
    lines[start:end] = new_kod
    kur.write_text("".join(lines), encoding="utf-8")
    print(f"Fixed lines {start+1}-{end} -> replaced with {len(new_kod)} lines")
else:
    print(f"Could not find target lines. start={start}, end={end}")
    for i in range(89, 95):
        print(f"  L{i+1}: {lines[i]!r}")
