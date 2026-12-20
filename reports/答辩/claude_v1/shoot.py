"""Screenshot every slide to _shots/ with headless Chrome (layout check)."""
import subprocess, pathlib, sys
here = pathlib.Path(__file__).resolve().parent
(here / '_shots').mkdir(exist_ok=True)
chrome = r"C:/Program Files/Google/Chrome/Application/chrome.exe"
n = (here / 'index.html').read_text(encoding='utf8').count('<section class="slide')
for i in range(1, n + 1):
    out = here / '_shots' / f's{i:02d}.png'
    subprocess.run([chrome, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--window-size=1600,900',
                    f'--screenshot={out}', f"{(here / 'index.html').as_uri()}#{i}"], capture_output=True, timeout=60)
print(n, 'slides')
