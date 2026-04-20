"""
TP — API de Détection de Faux Billets FCFA
Technologie : Python + FastAPI
KEYCE Informatique B2B - 2026
"""

from __future__ import annotations

import base64
import io
import json
import os
import random
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image

app = FastAPI(
    title="API Détection Faux Billets FCFA",
    description="API REST qui analyse une image de billet FCFA, la stocke, l'envoie à Gemini et retourne un verdict vocalisable.",
    version="2.0.0",
)

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
UPLOADS_DIR = ASSETS_DIR / "uploads"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")

# Base de données mémoire pour l'historique
historique_analyses: dict[int, dict] = {}
compteur = {"id": 0}


def nouvel_id() -> int:
    compteur["id"] += 1
    return compteur["id"]


def extension_depuis_type(content_type: str | None) -> str:
    extensions = {
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/png": ".png",
    }
    return extensions.get(content_type or "", ".bin")


def simuler_detection(image: Image.Image) -> dict:
    """
    Simulation locale minimale.
    En production réelle, cette étape serait remplacée par un modèle de détection spécialisé.
    """
    width, height = image.size
    mode = image.mode

    if mode != "RGB":
        image = image.convert("RGB")

    ratio = width / height if height > 0 else 0
    ratio_attendu = 2.5
    score_ratio = max(0, 1 - abs(ratio - ratio_attendu) / ratio_attendu)

    pixels = list(image.getdata())
    luminosite_moy = sum(sum(p) / 3 for p in pixels) / len(pixels) if pixels else 128

    confiance_base = 0.65 + (score_ratio * 0.25) + random.uniform(0.0, 0.09)
    confiance = round(min(confiance_base, 0.99), 2)
    authentique = confiance >= 0.8

    return {
        "authentique": authentique,
        "confiance": confiance,
        "details": {
            "largeur": width,
            "hauteur": height,
            "ratioFormat": round(ratio, 2),
            "ratioScore": round(score_ratio, 2),
            "luminosite": round(luminosite_moy, 2),
            "modeColorimetre": mode,
        },
    }


def analyser_avec_gemini(image_bytes: bytes, mime_type: str, fallback: dict) -> dict:
    """
    Appel REST vers Gemini.
    Si la clé n'est pas configurée ou si l'appel échoue, on garde un résultat exploitable.
    """
    api_key = ""
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    prompt = (
        "Tu analyses une image de billet FCFA. "
        "Réponds uniquement en JSON avec les clés: verdict, authentique, confiance, raison. "
        "verdict doit valoir AUTHENTIQUE ou FAUX. "
        "authentique doit être booléen. "
        "confiance doit être un nombre entre 0 et 1. "
        "raison doit être une phrase courte en français."
    )

    if not api_key:
        verdict = "AUTHENTIQUE" if fallback["authentique"] else "FAUX"
        return {
            "active": False,
            "modele": model,
            "statut": "non_configure",
            "message": "GEMINI_API_KEY non définie. Résultat Gemini simulé à partir de l'analyse locale.",
            "verdict": verdict,
            "authentique": fallback["authentique"],
            "confiance": fallback["confiance"],
            "raison": "Analyse locale utilisée comme secours.",
            "reponseBrute": None,
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": base64.b64encode(image_bytes).decode("utf-8"),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    request = urllib.request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            raw = json.loads(response.read().decode("utf-8"))

        candidate_text = (
            raw.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "{}")
        )
        parsed = json.loads(candidate_text)

        verdict = str(parsed.get("verdict", "AUTHENTIQUE" if fallback["authentique"] else "FAUX")).upper()
        authentique = bool(parsed.get("authentique", fallback["authentique"]))
        confiance = float(parsed.get("confiance", fallback["confiance"]))
        confiance = round(min(max(confiance, 0.0), 1.0), 2)

        return {
            "active": True,
            "modele": model,
            "statut": "ok",
            "message": "Analyse Gemini effectuée avec succès.",
            "verdict": verdict,
            "authentique": authentique,
            "confiance": confiance,
            "raison": parsed.get("raison", "Aucune justification fournie."),
            "reponseBrute": raw,
        }
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, json.JSONDecodeError, ValueError) as exc:
        verdict = "AUTHENTIQUE" if fallback["authentique"] else "FAUX"
        return {
            "active": False,
            "modele": model,
            "statut": "erreur",
            "message": f"Appel Gemini indisponible: {exc}",
            "verdict": verdict,
            "authentique": fallback["authentique"],
            "confiance": fallback["confiance"],
            "raison": "Le service Gemini n'a pas répondu correctement, verdict local conservé.",
            "reponseBrute": None,
        }


def construire_verdict_final(resultat_local: dict, resultat_gemini: dict) -> dict:
    verdict_gemini = resultat_gemini["verdict"]
    authentique = resultat_gemini["authentique"]
    confiance = resultat_gemini["confiance"]

    if resultat_gemini["statut"] != "ok":
        verdict_gemini = "AUTHENTIQUE" if resultat_local["authentique"] else "FAUX"
        authentique = resultat_local["authentique"]
        confiance = resultat_local["confiance"]

    return {
        "authentique": authentique,
        "confiance": confiance,
        "verdict": "AUTHENTIQUE" if verdict_gemini == "AUTHENTIQUE" else "FAUX",
        "messageVocal": (
            "Billet authentique." if authentique else "Attention, faux billet detecte."
        ),
    }


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def interface_principale(request: Request):
    base_url = str(request.base_url).rstrip("/")
    return f"""
<!DOCTYPE html>
<html lang="fr">
<head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Détection Faux Billets FCFA</title>
    <style>
        :root {{
            --bg: #f4efe5;
            --panel: #fffaf2;
            --ink: #14213d;
            --accent: #0f766e;
            --accent-2: #d97706;
            --line: #d9c7a7;
            --muted: #5f6b7a;
            --danger: #b42318;
        }}
        * {{ box-sizing: border-box; }}
        body {{
            margin: 0;
            font-family: "Segoe UI", Tahoma, sans-serif;
            background:
                radial-gradient(circle at top left, rgba(15,118,110,.22), transparent 32%),
                radial-gradient(circle at bottom right, rgba(217,119,6,.18), transparent 28%),
                var(--bg);
            color: var(--ink);
        }}
        .wrap {{
            width: min(1120px, calc(100% - 32px));
            margin: 32px auto 56px;
        }}
        .hero {{
            display: grid;
            grid-template-columns: 1.15fr .85fr;
            gap: 24px;
            align-items: stretch;
        }}
        .card {{
            background: rgba(255,250,242,.94);
            border: 1px solid var(--line);
            border-radius: 24px;
            box-shadow: 0 20px 40px rgba(20,33,61,.08);
            padding: 24px;
        }}
        .kicker {{
            display: inline-block;
            padding: 6px 12px;
            border-radius: 999px;
            background: rgba(15,118,110,.12);
            color: var(--accent);
            font-weight: 700;
            letter-spacing: .04em;
            text-transform: uppercase;
            font-size: 12px;
        }}
        h1 {{
            font-size: clamp(2rem, 5vw, 4rem);
            line-height: 1.04;
            margin: 14px 0 12px;
        }}
        .lead {{
            color: var(--muted);
            font-size: 1.04rem;
            line-height: 1.7;
            max-width: 62ch;
        }}
        .api-callout {{
            margin-top: 18px;
            padding: 16px;
            border-radius: 18px;
            background: linear-gradient(135deg, #14213d, #0f766e);
            color: white;
        }}
        .api-callout code {{
            font-size: .95rem;
            background: rgba(255,255,255,.12);
            padding: 3px 8px;
            border-radius: 8px;
        }}
        .flow {{
            display: grid;
            gap: 12px;
            margin: 0;
            padding: 0;
            list-style: none;
        }}
        .flow li {{
            padding: 16px;
            border: 1px solid var(--line);
            border-radius: 18px;
            background: white;
        }}
        .step {{
            color: var(--accent-2);
            font-size: .76rem;
            font-weight: 800;
            letter-spacing: .08em;
            text-transform: uppercase;
        }}
        .grid {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 24px;
            margin-top: 24px;
        }}
        .upload-box {{
            border: 2px dashed var(--line);
            border-radius: 22px;
            padding: 20px;
            background: rgba(255,255,255,.78);
        }}
        .actions {{
            display: flex;
            gap: 12px;
            flex-wrap: wrap;
            margin-top: 16px;
        }}
        button, .btn {{
            border: 0;
            border-radius: 14px;
            padding: 14px 18px;
            cursor: pointer;
            font-weight: 700;
            font-size: .98rem;
        }}
        .primary {{
            background: var(--accent);
            color: white;
        }}
        .secondary {{
            background: #14213d;
            color: white;
        }}
        input[type="file"] {{
            width: 100%;
            margin-top: 12px;
            padding: 12px;
            background: white;
            border: 1px solid var(--line);
            border-radius: 12px;
        }}
        .preview {{
            width: 100%;
            min-height: 280px;
            object-fit: contain;
            margin-top: 16px;
            border-radius: 18px;
            background: #ebe2d3;
        }}
        .status {{
            margin-top: 12px;
            padding: 12px 14px;
            border-radius: 12px;
            background: rgba(15,118,110,.08);
            color: var(--ink);
        }}
        .result {{
            display: grid;
            gap: 14px;
        }}
        .badge {{
            display: inline-flex;
            align-items: center;
            gap: 8px;
            width: fit-content;
            border-radius: 999px;
            padding: 8px 14px;
            font-weight: 800;
        }}
        .ok {{ background: rgba(15,118,110,.14); color: var(--accent); }}
        .ko {{ background: rgba(180,35,24,.1); color: var(--danger); }}
        pre {{
            margin: 0;
            white-space: pre-wrap;
            word-break: break-word;
            background: #101828;
            color: #f8fafc;
            padding: 16px;
            border-radius: 16px;
            overflow: auto;
        }}
        .muted {{ color: var(--muted); }}
        @media (max-width: 900px) {{
            .hero, .grid {{ grid-template-columns: 1fr; }}
        }}
    </style>
</head>
<body>
    <div class="wrap">
        <section class="hero">
            <div class="card">
                <span class="kicker">Interface + API + Gemini</span>
                <h1>Détection visuelle de faux billets FCFA avec verdict vocal</h1>
                <p class="lead">
                    Cette interface permet de prendre une photo ou d'uploader une image, de l'envoyer à l'API,
                    de stocker le fichier, de transmettre l'image à Gemini, puis d'annoncer vocalement si le billet
                    est authentique ou faux.
                </p>
                <div class="api-callout">
                    <strong>API mise en évidence dans le process</strong>
                    <p>Point central du workflow : <code>POST {base_url}/api/v1/billets/analyser</code></p>
                    <p>L'interface appelle cette route, la route stocke l'image, appelle Gemini, puis retourne le verdict final.</p>
                </div>
            </div>
            <div class="card">
                <ul class="flow">
                    <li><div class="step">Étape 1</div><strong>Capture / Upload</strong><div class="muted">Photo via caméra mobile ou image locale.</div></li>
                    <li><div class="step">Étape 2</div><strong>Stockage</strong><div class="muted">L'image est enregistrée dans <code>assets/uploads</code>.</div></li>
                    <li><div class="step">Étape 3</div><strong>API REST</strong><div class="muted">La route <code>/api/v1/billets/analyser</code> pilote tout le traitement.</div></li>
                    <li><div class="step">Étape 4</div><strong>Gemini</strong><div class="muted">Analyse complémentaire via clé <code>GEMINI_API_KEY</code>.</div></li>
                    <li><div class="step">Étape 5</div><strong>Retour vocal</strong><div class="muted">Le navigateur annonce le verdict avec la synthèse vocale.</div></li>
                </ul>
            </div>
        </section>

        <section class="grid">
            <div class="card">
                <h2>Envoyer un billet</h2>
                <div class="upload-box">
                    <label for="fileInput"><strong>Choisir une image ou ouvrir la caméra</strong></label>
                    <input id="fileInput" type="file" accept="image/png,image/jpeg" capture="environment" />
                    <div class="actions">
                        <button id="analyzeBtn" class="primary" type="button">Analyser via l'API</button>
                        <button id="speakBtn" class="secondary" type="button">Relire le dernier verdict</button>
                    </div>
                    <div id="status" class="status">Aucune analyse en cours.</div>
                    <img id="preview" class="preview" alt="Prévisualisation du billet" />
                </div>
            </div>

            <div class="card result">
                <h2>Résultat</h2>
                <div id="badge" class="badge ok">En attente d'analyse</div>
                <div><strong>Verdict vocal :</strong> <span id="spokenText">Aucun verdict disponible.</span></div>
                <div><strong>Image stockée :</strong> <a id="storedLink" href="#" target="_blank">Pas encore disponible</a></div>
                <div><strong>API utilisée :</strong> <code>POST /api/v1/billets/analyser</code></div>
                <div><strong>Gemini :</strong> <span id="geminiStatus">Non exécuté</span></div>
                <div><strong>Détails :</strong></div>
                <pre id="jsonResult">{{}}</pre>
            </div>
        </section>
    </div>

    <script>
        const fileInput = document.getElementById("fileInput");
        const preview = document.getElementById("preview");
        const statusBox = document.getElementById("status");
        const analyzeBtn = document.getElementById("analyzeBtn");
        const speakBtn = document.getElementById("speakBtn");
        const jsonResult = document.getElementById("jsonResult");
        const badge = document.getElementById("badge");
        const spokenText = document.getElementById("spokenText");
        const storedLink = document.getElementById("storedLink");
        const geminiStatus = document.getElementById("geminiStatus");

        let lastSpeech = "";

        function speak(text) {{
            if (!text || !("speechSynthesis" in window)) return;
            window.speechSynthesis.cancel();
            const utterance = new SpeechSynthesisUtterance(text);
            utterance.lang = "fr-FR";
            utterance.rate = 0.95;
            window.speechSynthesis.speak(utterance);
        }}

        fileInput.addEventListener("change", () => {{
            const file = fileInput.files[0];
            if (!file) return;
            preview.src = URL.createObjectURL(file);
            statusBox.textContent = `Fichier sélectionné : ${{file.name}}`;
        }});

        analyzeBtn.addEventListener("click", async () => {{
            const file = fileInput.files[0];
            if (!file) {{
                statusBox.textContent = "Sélectionnez d'abord une image.";
                return;
            }}

            const formData = new FormData();
            formData.append("fichier", file);

            statusBox.textContent = "Envoi à l'API en cours. Stockage, analyse et appel Gemini...";
            analyzeBtn.disabled = true;

            try {{
                const response = await fetch("/api/v1/billets/analyser", {{
                    method: "POST",
                    body: formData
                }});
                const data = await response.json();

                if (!response.ok) {{
                    throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail));
                }}

                jsonResult.textContent = JSON.stringify(data, null, 2);
                lastSpeech = data.messageVocal || "Analyse terminée.";
                spokenText.textContent = lastSpeech;
                storedLink.href = data.stockage?.url || "#";
                storedLink.textContent = data.stockage?.url || "Non disponible";
                geminiStatus.textContent = `${{data.gemini?.statut || "inconnu"}} - ${{data.gemini?.message || ""}}`;

                if (data.authentique) {{
                    badge.className = "badge ok";
                    badge.textContent = "Billet authentique";
                }} else {{
                    badge.className = "badge ko";
                    badge.textContent = "Faux billet";
                }}

                statusBox.textContent = "Réponse reçue depuis l'API.";
                speak(lastSpeech);
            }} catch (error) {{
                statusBox.textContent = `Erreur : ${{error.message}}`;
                badge.className = "badge ko";
                badge.textContent = "Analyse échouée";
            }} finally {{
                analyzeBtn.disabled = false;
            }}
        }});

        speakBtn.addEventListener("click", () => {{
            if (!lastSpeech) {{
                statusBox.textContent = "Aucun verdict à relire pour le moment.";
                return;
            }}
            speak(lastSpeech);
        }});
    </script>
</body>
</html>
"""


@app.post(
    "/api/v1/billets/analyser",
    tags=["Détection"],
    summary="Analyser un billet FCFA",
    description="""
Envoie une image d'un billet FCFA pour analyse.
Le fichier est stocké sur le serveur, analysé localement puis transmis à Gemini si la clé API est configurée.

Processus mis en évidence :
1. Upload ou capture côté interface
2. Envoi à `POST /api/v1/billets/analyser`
3. Stockage local dans `assets/uploads`
4. Analyse locale
5. Appel Gemini
6. Retour JSON + verdict vocalisable
    """,
)
async def analyser_billet(request: Request, fichier: UploadFile = File(..., description="Image du billet (JPG, PNG)")):
    types_autorises = ["image/jpeg", "image/png", "image/jpg"]
    if fichier.content_type not in types_autorises:
        raise HTTPException(
            status_code=400,
            detail={
                "type": "https://api.keyce.cm/erreurs/format-invalide",
                "title": "Format de fichier non supporté",
                "status": 400,
                "detail": f"Type '{fichier.content_type}' non autorisé. Utilisez JPG ou PNG.",
                "timestamp": datetime.now().isoformat(),
            },
        )

    contenu = await fichier.read()
    if not contenu:
        raise HTTPException(status_code=400, detail="Le fichier envoyé est vide.")

    try:
        image = Image.open(io.BytesIO(contenu))
        image.load()
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Impossible de lire l'image fournie: {exc}") from exc

    analyse_id = nouvel_id()
    extension = extension_depuis_type(fichier.content_type)
    nom_stockage = f"billet_{analyse_id}_{uuid4().hex[:8]}{extension}"
    chemin_stockage = UPLOADS_DIR / nom_stockage
    chemin_stockage.write_bytes(contenu)

    resultat_local = simuler_detection(image)
    resultat_gemini = analyser_avec_gemini(contenu, fichier.content_type or "image/jpeg", resultat_local)
    verdict_final = construire_verdict_final(resultat_local, resultat_gemini)

    url_image = f"{request.base_url}assets/uploads/{nom_stockage}".rstrip("/")
    analyse = {
        "id": analyse_id,
        "fichierOrigine": fichier.filename,
        "fichierStocke": nom_stockage,
        "authentique": verdict_final["authentique"],
        "confiance": verdict_final["confiance"],
        "verdict": verdict_final["verdict"],
        "messageVocal": verdict_final["messageVocal"],
        "analyseLe": datetime.now().isoformat(),
        "correlationId": str(uuid4()),
        "stockage": {
            "dossier": str(UPLOADS_DIR),
            "chemin": str(chemin_stockage),
            "url": url_image,
        },
        "api": {
            "nom": "API Détection Faux Billets FCFA",
            "pointEntree": "/api/v1/billets/analyser",
            "methode": "POST",
            "role": "Point central qui reçoit l'image, la stocke, orchestre l'analyse et retourne le verdict final.",
        },
        "processus": [
            "Image reçue depuis l'interface web ou un client HTTP.",
            "Image stockée dans assets/uploads.",
            "Analyse locale des caractéristiques de base.",
            "Transmission de l'image à Gemini si la clé API est configurée.",
            "Agrégation du verdict final et génération d'un message vocal.",
        ],
        "details": resultat_local["details"],
        "analyseLocale": resultat_local,
        "gemini": resultat_gemini,
    }

    historique_analyses[analyse_id] = analyse
    return JSONResponse(status_code=200, content=analyse)


@app.get(
    "/api/v1/billets/analyses",
    tags=["Détection"],
    summary="Historique de toutes les analyses",
)
def lister_analyses():
    return list(historique_analyses.values())


@app.get(
    "/api/v1/billets/analyses/{analyse_id}",
    tags=["Détection"],
    summary="Résultat d'une analyse spécifique",
)
def obtenir_analyse(analyse_id: int):
    if analyse_id not in historique_analyses:
        raise HTTPException(status_code=404, detail=f"Analyse #{analyse_id} introuvable")
    return historique_analyses[analyse_id]


@app.get(
    "/api/v1/billets/statistiques",
    tags=["Détection"],
    summary="Statistiques globales des analyses",
)
def statistiques():
    analyses = list(historique_analyses.values())
    total = len(analyses)
    nb_vrais = sum(1 for a in analyses if a["authentique"])
    nb_faux = total - nb_vrais
    conf_moy = round(sum(a["confiance"] for a in analyses) / total, 2) if total > 0 else 0

    return {
        "totalAnalyses": total,
        "billetsAuthentiques": nb_vrais,
        "fauxBillets": nb_faux,
        "tauxFaux": round(nb_faux / total * 100, 1) if total > 0 else 0,
        "confianceMoyenne": conf_moy,
        "apiOrchestratrice": "/api/v1/billets/analyser",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("billet_api:app", host="0.0.0.0", port=8001, reload=True)
