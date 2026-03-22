"""
Extracteur de Factures — Version Railway/Render
Serveur web accessible depuis iPhone partout dans le monde
"""

import os, json, hashlib, imaplib, email, email.header, smtplib, base64, zipfile, io
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from datetime import date, datetime
from pathlib import Path
from flask import Flask, render_template, request, jsonify, send_file, session
from functools import wraps

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", os.urandom(32))

# ── Mot de passe d'acces a l'app (protection basique) ─────────────────────
APP_PASSWORD = os.environ.get("APP_PASSWORD", "factures2026")

# ── Stockage en memoire (Railway ne persiste pas les fichiers) ─────────────
_store = {
    "config":     {},
    "historique": {},
    "session_mdp": "",
    "resultats":  [],
}

DEFAULT_CONFIG = {
    "email_recherche":   "",
    "nom_compagnie":     "",
    "email_comptable":   "",
    "nom_dossier":       "Factures_{date}",
    "mots_cles":         ["facture","invoice","recu","receipt","bill","statement",
                          "etat de compte","état de compte","releve","relevé"],
    "date_debut":        "",
    "date_fin":          "",
    "envoyer_email":     True,
    "serveur_imap":      "",
    "serveur_smtp":      "",
    "port_smtp":         587,
    "filtre_pj":         "tous",
    "types_pj":          ["pdf"],
    "filtre_expediteur": "",
    "filtre_exact":      False,
    "filtre_compagnie":  False,
}

IMAP_PRESETS = {
    "gmail.com":      {"imap":"imap.gmail.com",        "smtp":"smtp.gmail.com",        "port":587},
    "googlemail.com": {"imap":"imap.gmail.com",        "smtp":"smtp.gmail.com",        "port":587},
    "outlook.com":    {"imap":"outlook.office365.com", "smtp":"smtp.office365.com",    "port":587},
    "hotmail.com":    {"imap":"outlook.office365.com", "smtp":"smtp.office365.com",    "port":587},
    "live.com":       {"imap":"outlook.office365.com", "smtp":"smtp.office365.com",    "port":587},
    "yahoo.com":      {"imap":"imap.mail.yahoo.com",   "smtp":"smtp.mail.yahoo.com",   "port":587},
    "yahoo.ca":       {"imap":"imap.mail.yahoo.com",   "smtp":"smtp.mail.yahoo.com",   "port":587},
    "icloud.com":     {"imap":"imap.mail.me.com",      "smtp":"smtp.mail.me.com",      "port":587},
    "me.com":         {"imap":"imap.mail.me.com",      "smtp":"smtp.mail.me.com",      "port":587},
}


def get_config():
    cfg = DEFAULT_CONFIG.copy()
    cfg.update(_store["config"])
    return cfg


def hash_facture(nom, exp, sujet):
    return hashlib.md5((nom+"|"+exp+"|"+sujet).lower().encode()).hexdigest()


def decoder_h(v):
    if not v: return ""
    res = []
    for p, cs in email.header.decode_header(v):
        if isinstance(p, bytes):
            try: res.append(p.decode(cs or "utf-8", errors="replace"))
            except: res.append(p.decode("latin-1", errors="replace"))
        else: res.append(str(p))
    return " ".join(res)


def get_corps(msg):
    corps = ""
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                try: corps = part.get_payload(decode=True).decode("utf-8",errors="replace").lower(); break
                except: pass
    else:
        try: corps = msg.get_payload(decode=True).decode("utf-8",errors="replace").lower()
        except: pass
    return corps


def get_pjs(msg):
    pjs = []
    for part in msg.walk():
        nom = part.get_filename()
        if nom:
            nom = decoder_h(nom)
            ext = Path(nom).suffix.lower().lstrip(".")
            data = part.get_payload(decode=True)
            if data:
                pjs.append({"nom":nom,"ext":ext,"data":data,"mime":part.get_content_type()})
    return pjs


def est_valide(msg, cfg, pjs):
    mots  = [k.lower() for k in cfg["mots_cles"]]
    suj   = decoder_h(msg.get("Subject","")).lower()
    exp   = decoder_h(msg.get("From","")).lower()
    corps = get_corps(msg)
    if not any(k in suj or k in corps for k in mots):
        return False
    if cfg.get("filtre_compagnie") and cfg.get("nom_compagnie"):
        comp = cfg["nom_compagnie"].lower().strip()
        if comp not in suj and comp not in corps and comp not in exp:
            return False
    filtre_exp = cfg.get("filtre_expediteur","").strip().lower()
    if filtre_exp and filtre_exp not in exp:
        return False
    filtre_pj = cfg.get("filtre_pj","tous")
    types_pj  = [t.lower() for t in cfg.get("types_pj",["pdf"])]
    pjs_ok    = [p for p in pjs if "all" in types_pj or p["ext"] in types_pj]
    if filtre_pj == "avec_pj" and not pjs_ok:
        return False
    if filtre_pj == "sans_pj" and pjs:
        return False
    return True


# ── Protection par mot de passe ────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            if request.is_json:
                return jsonify({"ok":False,"erreur":"Non autorise. Connectez-vous d'abord."}), 401
            return render_template("index.html")
        return f(*args, **kwargs)
    return decorated


# ══════════════════════════════════════════════════════════════════════════
#  ROUTES
# ══════════════════════════════════════════════════════════════════════════

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/login", methods=["POST"])
def login():
    data = request.json
    if data.get("password") == APP_PASSWORD:
        session["logged_in"] = True
        session.permanent = True
        return jsonify({"ok":True})
    return jsonify({"ok":False,"erreur":"Mot de passe incorrect."})

@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    _store["session_mdp"] = ""
    return jsonify({"ok":True})

@app.route("/api/statut")
def statut():
    connecte = bool(_store.get("session_mdp"))
    em = get_config().get("email_recherche","")
    logged = session.get("logged_in", False)
    return jsonify({"connecte":connecte,"email":em,"logged":logged})

@app.route("/api/config", methods=["GET"])
@login_required
def get_config_route():
    cfg = get_config()
    return jsonify(cfg)

@app.route("/api/config", methods=["POST"])
@login_required
def set_config():
    _store["config"].update(request.json)
    return jsonify({"ok":True})

@app.route("/api/connecter", methods=["POST"])
@login_required
def connecter():
    data = request.json
    em   = data.get("email","").strip()
    mdp  = data.get("mdp","").replace(" ","")
    dom  = em.split("@")[-1].lower() if "@" in em else ""
    preset = IMAP_PRESETS.get(dom, {"imap":"","smtp":"","port":587})
    imap = preset["imap"] or data.get("imap","")
    if not em or not mdp or not imap:
        return jsonify({"ok":False,"erreur":"Email, mot de passe et serveur IMAP requis."})
    try:
        conn = imaplib.IMAP4_SSL(imap, 993)
        conn.login(em, mdp)
        conn.logout()
        _store["session_mdp"] = mdp
        _store["config"]["email_recherche"] = em
        _store["config"]["serveur_imap"]    = imap
        _store["config"]["serveur_smtp"]    = preset["smtp"]
        _store["config"]["port_smtp"]       = preset["port"]
        return jsonify({"ok":True,"email":em})
    except Exception as e:
        return jsonify({"ok":False,"erreur":str(e)})

@app.route("/api/rechercher", methods=["POST"])
@login_required
def rechercher():
    cfg = get_config()
    mdp = _store.get("session_mdp","")
    if not mdp:
        return jsonify({"ok":False,"erreur":"Non connecte. Entrez votre email et mot de passe."})
    try:
        mail = imaplib.IMAP4_SSL(cfg["serveur_imap"], 993)
        mail.login(cfg["email_recherche"], mdp)
        mail.select("INBOX")

        parts = []
        if cfg["date_debut"]:
            try:
                d = datetime.strptime(cfg["date_debut"],"%Y-%m-%d")
                parts.append('SINCE "'+d.strftime("%d-%b-%Y")+'"')
            except: pass
        if cfg["date_fin"]:
            try:
                d = datetime.strptime(cfg["date_fin"],"%Y-%m-%d")
                parts.append('BEFORE "'+d.strftime("%d-%b-%Y")+'"')
            except: pass
        if cfg.get("filtre_expediteur"):
            parts.append('FROM "'+cfg["filtre_expediteur"]+'"')
        req = " ".join(parts) if parts else "ALL"

        _, data = mail.search(None, req)
        ids = data[0].split() if data[0] else []

        types_actifs = [t.lower() for t in cfg.get("types_pj",["pdf"])]
        resultats = []

        for uid in ids:
            _, md = mail.fetch(uid,"(RFC822)")
            msg   = email.message_from_bytes(md[0][1])
            pjs   = get_pjs(msg)
            if est_valide(msg, cfg, pjs):
                suj  = decoder_h(msg.get("Subject","(sans sujet)"))
                exp  = decoder_h(msg.get("From",""))
                dmsg = decoder_h(msg.get("Date",""))[:16]
                pjs_ok = [p for p in pjs if "all" in types_actifs or p["ext"] in types_actifs]
                deja   = any(hash_facture(p["nom"],exp,suj) in _store["historique"] for p in pjs_ok)
                pjs_b64= [{"nom":p["nom"],"ext":p["ext"],
                           "data":base64.b64encode(p["data"]).decode()} for p in pjs_ok]
                resultats.append({
                    "id":uid.decode(), "sujet":suj, "expediteur":exp,
                    "date":dmsg, "pjs":pjs_b64, "nb_pj":len(pjs_ok), "deja":deja
                })

        mail.logout()
        _store["resultats"] = resultats
        liste = [{"id":r["id"],"sujet":r["sujet"],"expediteur":r["expediteur"],
                  "date":r["date"],"nb_pj":r["nb_pj"],"deja":r["deja"]} for r in resultats]
        return jsonify({"ok":True,"resultats":liste,"total":len(liste)})
    except Exception as e:
        return jsonify({"ok":False,"erreur":str(e)})

@app.route("/api/telecharger", methods=["POST"])
@login_required
def telecharger():
    data    = request.json
    ids_sel = set(data.get("ids",[]))
    cfg     = get_config()
    mdp     = _store.get("session_mdp","")
    selects = [r for r in _store["resultats"] if r["id"] in ids_sel]
    if not selects:
        return jsonify({"ok":False,"erreur":"Aucune facture selectionnee."})

    zip_buffer = io.BytesIO()
    resume = []
    with zipfile.ZipFile(zip_buffer,"w",zipfile.ZIP_DEFLATED) as zf:
        for f in selects:
            for pj in f["pjs"]:
                data_bytes = base64.b64decode(pj["data"])
                zf.writestr(pj["nom"], data_bytes)
                h = hash_facture(pj["nom"],f["expediteur"],f["sujet"])
                _store["historique"][h] = {
                    "date_envoi": date.today().strftime("%Y-%m-%d"),
                    "expediteur": f["expediteur"],
                    "sujet":      f["sujet"],
                    "fichier":    pj["nom"]
                }
            resume.append({"date":f["date"],"expediteur":f["expediteur"],
                           "sujet":f["sujet"],"nb_pj":len(f["pjs"])})

    # Envoyer email au comptable si configure
    if cfg.get("envoyer_email") and cfg.get("email_comptable") and mdp:
        try:
            _envoyer_smtp(cfg, mdp, resume, selects)
        except Exception as e:
            print("Erreur envoi email:", e)

    zip_buffer.seek(0)
    nom_zip = "Factures_"+date.today().strftime("%Y-%m-%d")+".zip"
    return send_file(zip_buffer, mimetype="application/zip",
                     as_attachment=True, download_name=nom_zip)

def _envoyer_smtp(cfg, mdp, resume, selects):
    lignes = ""
    for r in resume:
        lignes += ("<tr><td style='padding:8px;border-bottom:1px solid #eee'>"+r["date"]+
                   "</td><td style='padding:8px;border-bottom:1px solid #eee'>"+r["expediteur"]+
                   "</td><td style='padding:8px;border-bottom:1px solid #eee'>"+r["sujet"]+"</td></tr>")
    html = ("<div style='font-family:-apple-system,Helvetica,sans-serif;max-width:600px'>"
            "<h2 style='color:#007AFF'>Factures — "+cfg["nom_compagnie"]+"</h2>"
            "<p>Bonjour, voici les factures detectees.</p>"
            "<table style='width:100%;border-collapse:collapse;font-size:14px'>"
            "<thead><tr style='background:#F2F2F7'>"
            "<th style='padding:10px 8px;text-align:left'>Date</th>"
            "<th style='padding:10px 8px;text-align:left'>Expediteur</th>"
            "<th style='padding:10px 8px;text-align:left'>Sujet</th>"
            "</tr></thead><tbody>"+lignes+"</tbody></table>"
            "<p style='color:#8A8A8E;font-size:12px'>Extracteur de Factures</p></div>")
    msg = MIMEMultipart()
    msg["From"]    = cfg["email_recherche"]
    msg["To"]      = cfg["email_comptable"]
    msg["Subject"] = "Factures "+cfg["nom_compagnie"]+" — "+date.today().strftime("%Y-%m-%d")
    msg.attach(MIMEText(html,"html"))
    for f in selects:
        for pj in f["pjs"]:
            p = MIMEBase("application","octet-stream")
            p.set_payload(base64.b64decode(pj["data"])); encoders.encode_base64(p)
            p.add_header("Content-Disposition",'attachment; filename="'+pj["nom"]+'"')
            msg.attach(p)
    with smtplib.SMTP(cfg.get("serveur_smtp",""), int(cfg.get("port_smtp",587))) as s:
        s.starttls(); s.login(cfg["email_recherche"], mdp)
        s.sendmail(cfg["email_recherche"], cfg["email_comptable"], msg.as_string())

@app.route("/api/historique")
@login_required
def get_historique():
    items = sorted(_store["historique"].values(),
                   key=lambda x: x.get("date_envoi",""), reverse=True)
    return jsonify(items)

@app.route("/api/historique/effacer", methods=["POST"])
@login_required
def effacer_historique():
    _store["historique"] = {}
    return jsonify({"ok":True})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
