"""Build a static bilingual site. The same files also work over file://."""
from pathlib import Path
from translate import english

root = Path(__file__).resolve().parents[1]
src = root / "src"
viewer = src / "viewer"
data = root / "data"
out = root / "dist"
out.mkdir(exist_ok=True)

def read(name, folder=viewer):
    return (folder / name).read_text(encoding="utf8")

def emit(name, value):
    (out / name).write_text(value, encoding="utf8", newline="\n")

def combine(names, ext):
    return "\n".join(read(name + ext) for name in names.split())

for name, var in [("payload", "f01Archive"), ("soot", "sootArchive")]:
    emit(name + ".js", f"window.{var}=" + read(name + ".dat", data) + ";\n")

code = combine("app scene volume facade sensors policy overlay dispatch", ".js")
css = combine("style scene dispatch sensors policy overlay", ".css")
html = (read("shell.html").replace("<!--OPERATIONS-->", read("dispatch.html"))
        .replace("<!--SENSOR_PANEL-->", read("sensors.html"))
        .replace("<!--ADVICE_PANEL-->", read("policy.html"))
        .replace("/*CSS*/", css).replace("/*CODE*/", code))
for key, name in dict(TOWER="tower.dat", BUILDING="shell3d.json", MONITOR="fire_monitor.json",
                      SENSORS="sensors.json", POLICY="policy_map.json", TOWER_EDGES="tower_edges.json").items():
    token = "__" + key + "__"
    assert html.count(token) == 1, token
    html = html.replace(token, read(name, data))

emit("library.js", "window.f01Library=" + read("library.json", data) + ";")
for asset in ["gateway.js", "console.js", "console.css"]:
    emit(asset, read(asset, src))
for name, page in [("index.html", html), ("en.html", english(html))]:
    page = page.replace("</head>", '<link rel="stylesheet" href="./console.css"></head>')
    page = page.replace("</body>", """
<script src="./library.js"></script>
<script src="./gateway.js"></script>
<script src="./console.js"></script>
<script>boot()</script>
</body>""")
    emit(name, page)
    print("Built", out / name)
