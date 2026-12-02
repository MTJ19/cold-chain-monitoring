"""Package the existing Frostline pages for Streamlit's component transport."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parents[1] / "frontend"
target = root / "streamlit_component"
for source in (root / "public").iterdir():
    if source.is_dir():
        shutil.copytree(source, target / source.name, dirs_exist_ok=True)
    else:
        shutil.copy2(source, target / source.name)
for name in ("index.html", "dashboard.html"):
    path = target / name
    text = path.read_text().replace('src="/', 'src="./').replace('href="/landing', 'href="./landing').replace('href="/styles', 'href="./styles').replace('href="/snowflake', 'href="./snowflake')
    text = text.replace("<head>", '<head><script src="./bridge.js"></script>')
    path.write_text(text)
# The React bundle's absolute assets and navigation need component-relative paths.
path = target / "landing.js"
text = path.read_text().replace('"/media/', '"./media/').replace('"/snowflake.svg"', '"./snowflake.svg"').replace('"/dashboard.html', '"./dashboard.html')
path.write_text(text)
