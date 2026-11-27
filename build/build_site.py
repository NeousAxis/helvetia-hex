"""Assemble le site public de Helvetia Hex (dossier à téléverser tel quel sous /carte/).

Usage: python3 build/build_site.py [prod|local]
  prod  : site/carte/            pour https://regenereplus.ch/carte/
  local : site-local/carte/      pour un test avec `php -S` (e-mails écrits dans api/data/mail.log)
La configuration secrète (poivre de hachage, clé de modération) est créée une fois dans .secrets/config.php
et n'est jamais affichée.
"""
import json, os, secrets, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
mode = sys.argv[1] if len(sys.argv) > 1 else "prod"
OUT = os.path.join(ROOT, "site" if mode == "prod" else "site-local", "carte")

HEAD = ('<!doctype html><html lang="fr"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="hh-api" content="api/">'
        '<meta name="description" content="Carte de la Suisse réelle en 7 060 cases hexagonales, construite à partir des données ouvertes fédérales, pour montrer l\'impact des actions durables sur l\'ensemble du territoire.">'
        '<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 20 22%22%3E%3Cpath d=%22M10 0l10 5.5v11L10 22 0 16.5v-11z%22 fill=%22%23e2483c%22/%3E%3Cpath d=%22M8.35 5.5h3.3v3.85h3.85v3.3h-3.85v3.85h-3.3v-3.85H4.5v-3.3h3.85z%22 fill=%22%23fff%22/%3E%3C/svg%3E">'
        '<style>:root{color-scheme:dark;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px)}'
        'body{margin:0;font:14px system-ui,sans-serif}img{max-width:100%}[hidden]{display:none!important}</style></head><body>')
TAIL = "</body></html>\n"

DENY = """<IfModule mod_authz_core.c>
  Require all denied
</IfModule>
<IfModule !mod_authz_core.c>
  Order allow,deny
  Deny from all
</IfModule>
"""
API_HT = """<FilesMatch "^(lib|config)\\.php$">
""" + "\n".join("  " + l for l in DENY.strip().splitlines()) + """
</FilesMatch>
Options -Indexes
"""
CARTE_HT = """# Helvetia Hex: dossier autonome, la réécriture de l'application du site ne s'applique pas ici
RewriteEngine On
DirectoryIndex index.html
Options -Indexes
AddType application/json .json
<IfModule mod_deflate.c>
  AddOutputFilterByType DEFLATE application/json text/html application/javascript text/css
</IfModule>
<IfModule mod_headers.c>
  <FilesMatch "\\.json$">
    Header set Cache-Control "public, max-age=86400"
  </FilesMatch>
  Header always set X-Content-Type-Options "nosniff"
  Header always set Referrer-Policy "strict-origin-when-cross-origin"
</IfModule>
"""


def php_str(s):
    return "'" + s.replace("\\", "\\\\").replace("'", "\\'") + "'"


def config(mode):
    sec_dir = os.path.join(ROOT, ".secrets")
    os.makedirs(sec_dir, exist_ok=True)
    sec_file = os.path.join(sec_dir, "secrets.json")
    if not os.path.exists(sec_file):
        with open(sec_file, "w") as f:
            json.dump({"pepper": secrets.token_hex(32), "admin_key": secrets.token_urlsafe(24)}, f)
        os.chmod(sec_file, 0o600)
    with open(sec_file) as f:
        sec = json.load(f)
    if mode == "prod":
        site, origins, mail_mode = "https://regenereplus.ch/carte/", ["https://regenereplus.ch", "https://www.regenereplus.ch"], "mail"
    else:
        site, origins, mail_mode = "http://localhost:8091/carte/", ["http://localhost:8091", "http://127.0.0.1:8091"], "log"
        sec = {"pepper": "local-test-pepper", "admin_key": "local-test-key"}
    return ("<?php\n// Généré par build/build_site.py. Ne pas publier ce fichier ailleurs que sur le serveur.\nreturn [\n"
            f"    'site_url' => {php_str(site)},\n"
            f"    'allowed_origins' => [{', '.join(php_str(o) for o in origins)}],\n"
            "    'mail_from' => 'Helvetia Hex <hello@regenereplus.ch>',\n"
            "    'mail_envelope' => 'hello@regenereplus.ch',\n"
            f"    'mail_mode' => {php_str(mail_mode)},\n"
            "    'daily_mail_cap' => 300,\n"
            f"    'mod_email' => {php_str(sec.get('mod_email', 'hello@regenereplus.ch'))},\n"
            f"    'pepper' => {php_str(sec['pepper'])},\n"
            f"    'admin_key' => {php_str(sec['admin_key'])},\n"
            "];\n")


if os.path.exists(OUT):
    keep = os.path.join(OUT, "api", "data", "actions.json")
    saved = open(keep, "rb").read() if (mode == "local" and os.path.exists(keep)) else None
    shutil.rmtree(OUT)
else:
    saved = None
os.makedirs(os.path.join(OUT, "data"))
os.makedirs(os.path.join(OUT, "api", "data"))

with open(os.path.join(ROOT, "index.html"), encoding="utf-8") as f:
    page = f.read()
# empreinte de chaque fichier de données dans son adresse: un navigateur ne garde jamais une ancienne version en cache
import hashlib
for n in ("world.json", "features.json", "series.json", "references.json", "land.json"):
    src = os.path.join(ROOT, "data", n)
    if os.path.exists(src):
        h = hashlib.sha256(open(src, "rb").read()).hexdigest()[:10]
        page = page.replace(f'"data/{n}"', f'"data/{n}?v={h}"')
with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
    f.write(HEAD + page + TAIL)
for n in ("world.json", "features.json", "series.json", "references.json", "land.json"):
    if os.path.exists(os.path.join(ROOT, "data", n)):
        shutil.copy(os.path.join(ROOT, "data", n), os.path.join(OUT, "data", n))
for n in ("lib.php", "actions.php", "confirm.php", "remove.php", "admin.php"):
    shutil.copy(os.path.join(ROOT, "api", n), os.path.join(OUT, "api", n))
with open(os.path.join(ROOT, "data", "world.json"), encoding="utf-8") as f:
    W = json.load(f)
with open(os.path.join(OUT, "api", "data", "communes.json"), "w", encoding="utf-8") as f:
    json.dump({str(n): name for n, name in zip(W["communes"]["nr"], W["communes"]["n"])}, f, ensure_ascii=False)
# référence pour le contrôle des déclarations: canton de chaque commune et valeurs fédérales par année
with open(os.path.join(ROOT, "data", "series.json"), encoding="utf-8") as f:
    SR = json.load(f)
CC = W["communes"]
def yearly(block, i, years=None):
    ys = block["years"]
    return {str(y): v for y, v in zip(ys, block["com"][i]) if v is not None and (years is None or y >= years)}
fos_year = SR["heating"]["date"][-4:]
ref = {"kt": {}, "fed": {}}
for i, nr in enumerate(CC["nr"]):
    ref["kt"][str(nr)] = W["cantons"][CC["kt"][i]]["ab"]
    fed = {"ecar": yearly(SR["ecar"], i), "heat": yearly(SR["heat"], i), "pvkw": yearly(SR["pv"], i, 2010)}
    if SR["heating"]["com"]["n"][i]:
        fed["fos"] = {fos_year: SR["heating"]["com"]["fos"][i]}
    ref["fed"][str(nr)] = fed
with open(os.path.join(OUT, "api", "data", "ref.json"), "w", encoding="utf-8") as f:
    json.dump(ref, f, separators=(",", ":"))
with open(os.path.join(OUT, "api", "config.php"), "w", encoding="utf-8") as f:
    f.write(config(mode))
with open(os.path.join(OUT, ".htaccess"), "w") as f:
    f.write(CARTE_HT)
with open(os.path.join(OUT, "api", ".htaccess"), "w") as f:
    f.write(API_HT)
with open(os.path.join(OUT, "api", "data", ".htaccess"), "w") as f:
    f.write(DENY)
if saved:
    with open(os.path.join(OUT, "api", "data", "actions.json"), "wb") as f:
        f.write(saved)
total = sum(os.path.getsize(os.path.join(d, x)) for d, _, fs in os.walk(OUT) for x in fs)
print(f"{mode}: {OUT} ({total // 1024} Ko)")
