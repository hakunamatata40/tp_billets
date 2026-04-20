"""
API REST - Gestion de Notes Étudiants
Technologie : Python + FastAPI
Auteur      : Dieudonne YANAVA KEYCE Informatique B2B
Date        : 2026
"""

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List
from datetime import datetime
from uuid import uuid4
import uvicorn

# ─────────────────────────────────────────────
# Initialisation de l'application
# ─────────────────────────────────────────────

app = FastAPI(
    title="API Gestion de Notes Étudiants",
    description="API REST pour la gestion des étudiants, matières et notes - KEYCE B2B",
    version="1.0.0",
    docs_url="/docs",       # Swagger UI accessible ici
    redoc_url="/redoc",     # ReDoc accessible ici
)

# ─────────────────────────────────────────────
# Base de données en mémoire (simulation)
# En production, on utiliserait PostgreSQL + SQLAlchemy
# ─────────────────────────────────────────────

db_etudiants = {}
db_matieres  = {}
db_notes     = {}
compteur_ids = {"etudiants": 0, "matieres": 0, "notes": 0}

def nouvel_id(table: str) -> int:
    compteur_ids[table] += 1
    return compteur_ids[table]

# ─────────────────────────────────────────────
# Schémas Pydantic (validation automatique)
# ─────────────────────────────────────────────

class EtudiantCreation(BaseModel):
    nom:      str = Field(..., min_length=2, max_length=100, example="Dieudonne")
    prenom:   str = Field(..., min_length=2, max_length=100, example="Yanava")
    email:    str = Field(..., example="yanava@keyce.cm")
    filiere:  str = Field(..., example="Informatique")
    niveau:   str = Field(..., example="Bachelor 2")

class Etudiant(EtudiantCreation):
    id:               int
    matricule:        str
    dateInscription:  str

class MatiereCreation(BaseModel):
    code:        str   = Field(..., min_length=2, max_length=20,  example="DEV-API")
    nom:         str   = Field(..., min_length=3, max_length=150, example="Développement API REST")
    coefficient: float = Field(..., ge=0.5, le=10.0, example=3.0)
    enseignant:  str   = Field(default="", example="M. Fomekong")

class Matiere(MatiereCreation):
    id: int

class NoteCreation(BaseModel):
    etudiantId:  int
    matiereId:   int
    valeur:      float = Field(..., ge=0, le=20, example=14.5)
    type:        str   = Field(..., example="EXAMEN")  # DEVOIR, EXAMEN, TP, RATTRAPAGE
    commentaire: str   = Field(default="", example="Bon travail")

class NoteModification(BaseModel):
    valeur:      Optional[float] = Field(None, ge=0, le=20)
    commentaire: Optional[str]   = None

class Note(BaseModel):
    id:              int
    etudiant:        Etudiant
    matiere:         Matiere
    valeur:          float
    type:            str
    commentaire:     str
    dateAttribution: str

# ─────────────────────────────────────────────
# Fonctions utilitaires
# ─────────────────────────────────────────────

def erreur_rfc7807(status: int, titre: str, detail: str, instance: str) -> dict:
    """Génère une erreur au format RFC 7807 (standard du cours)"""
    return {
        "type":          f"https://api.keyce.cm/erreurs/{status}",
        "title":         titre,
        "status":        status,
        "detail":        detail,
        "instance":      instance,
        "timestamp":     datetime.now().isoformat(),
        "correlationId": str(uuid4())
    }

def calculer_mention(moyenne: float) -> str:
    if moyenne >= 16: return "Très Bien"
    if moyenne >= 14: return "Bien"
    if moyenne >= 12: return "Assez Bien"
    if moyenne >= 10: return "Passable"
    return "Insuffisant"

# ─────────────────────────────────────────────
# ROUTES — ÉTUDIANTS
# ─────────────────────────────────────────────

@app.get("/api/v1/etudiants", tags=["Étudiants"], summary="Lister tous les étudiants")
def lister_etudiants(
    page:      int = Query(1, ge=1),
    taille:    int = Query(20, ge=1, le=100),
    recherche: Optional[str] = None
):
    etudiants = list(db_etudiants.values())

    # Filtrage par recherche (nom ou matricule)
    if recherche:
        recherche = recherche.lower()
        etudiants = [
            e for e in etudiants
            if recherche in e["nom"].lower() or
               recherche in e["prenom"].lower() or
               recherche in e["matricule"].lower()
        ]

    # Pagination
    total  = len(etudiants)
    debut  = (page - 1) * taille
    fin    = debut + taille

    return {
        "total":   total,
        "page":    page,
        "taille":  taille,
        "donnees": etudiants[debut:fin]
    }


@app.post("/api/v1/etudiants", tags=["Étudiants"], status_code=201, summary="Créer un étudiant")
def creer_etudiant(data: EtudiantCreation):
    # Vérifier si l'email existe déjà
    for e in db_etudiants.values():
        if e["email"] == data.email:
            raise HTTPException(
                status_code=409,
                detail=erreur_rfc7807(409, "Conflit", f"Email '{data.email}' déjà utilisé", "/api/v1/etudiants")
            )

    eid       = nouvel_id("etudiants")
    matricule = f"ETU{datetime.now().year}{eid:04d}"
    etudiant  = {
        "id":               eid,
        "matricule":        matricule,
        "nom":              data.nom,
        "prenom":           data.prenom,
        "email":            data.email,
        "filiere":          data.filiere,
        "niveau":           data.niveau,
        "dateInscription":  datetime.now().isoformat()
    }
    db_etudiants[eid] = etudiant
    return etudiant


@app.get("/api/v1/etudiants/{etudiant_id}", tags=["Étudiants"], summary="Obtenir un étudiant")
def obtenir_etudiant(etudiant_id: int):
    if etudiant_id not in db_etudiants:
        raise HTTPException(
            status_code=404,
            detail=erreur_rfc7807(404, "Non trouvé", f"Étudiant #{etudiant_id} introuvable", f"/api/v1/etudiants/{etudiant_id}")
        )
    return db_etudiants[etudiant_id]


@app.put("/api/v1/etudiants/{etudiant_id}", tags=["Étudiants"], summary="Modifier un étudiant")
def modifier_etudiant(etudiant_id: int, data: EtudiantCreation):
    if etudiant_id not in db_etudiants:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Étudiant #{etudiant_id} introuvable", f"/api/v1/etudiants/{etudiant_id}"))
    
    etudiant = db_etudiants[etudiant_id]
    etudiant.update({
        "nom":     data.nom,
        "prenom":  data.prenom,
        "email":   data.email,
        "filiere": data.filiere,
        "niveau":  data.niveau,
    })
    return etudiant


@app.delete("/api/v1/etudiants/{etudiant_id}", tags=["Étudiants"], status_code=204, summary="Supprimer un étudiant")
def supprimer_etudiant(etudiant_id: int):
    if etudiant_id not in db_etudiants:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Étudiant #{etudiant_id} introuvable", f"/api/v1/etudiants/{etudiant_id}"))
    del db_etudiants[etudiant_id]


@app.get("/api/v1/etudiants/{etudiant_id}/notes", tags=["Étudiants"], summary="Bulletin d'un étudiant")
def bulletin_etudiant(etudiant_id: int):
    if etudiant_id not in db_etudiants:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Étudiant #{etudiant_id} introuvable", f"/api/v1/etudiants/{etudiant_id}/notes"))
    
    etudiant      = db_etudiants[etudiant_id]
    notes_etu     = [n for n in db_notes.values() if n["etudiantId"] == etudiant_id]
    
    total_points  = 0.0
    total_coef    = 0.0
    details       = []

    for note in notes_etu:
        matiere     = db_matieres.get(note["matiereId"])
        if matiere:
            coef          = matiere["coefficient"]
            total_points += note["valeur"] * coef
            total_coef   += coef
            details.append({
                "matiere":  matiere["nom"],
                "note":     note["valeur"],
                "type":     note["type"],
                "coefficient": coef
            })

    moyenne = round(total_points / total_coef, 2) if total_coef > 0 else 0.0

    return {
        "etudiant":        etudiant,
        "moyenneGenerale": moyenne,
        "mention":         calculer_mention(moyenne),
        "notes":           details
    }


# ─────────────────────────────────────────────
# ROUTES — MATIÈRES
# ─────────────────────────────────────────────

@app.get("/api/v1/matieres", tags=["Matières"], summary="Lister toutes les matières")
def lister_matieres():
    return list(db_matieres.values())


@app.post("/api/v1/matieres", tags=["Matières"], status_code=201, summary="Créer une matière")
def creer_matiere(data: MatiereCreation):
    for m in db_matieres.values():
        if m["code"] == data.code:
            raise HTTPException(status_code=409, detail=erreur_rfc7807(409, "Conflit", f"Code matière '{data.code}' déjà utilisé", "/api/v1/matieres"))
    
    mid     = nouvel_id("matieres")
    matiere = {
        "id":          mid,
        "code":        data.code,
        "nom":         data.nom,
        "coefficient": data.coefficient,
        "enseignant":  data.enseignant
    }
    db_matieres[mid] = matiere
    return matiere


@app.get("/api/v1/matieres/{matiere_id}", tags=["Matières"], summary="Obtenir une matière")
def obtenir_matiere(matiere_id: int):
    if matiere_id not in db_matieres:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Matière #{matiere_id} introuvable", f"/api/v1/matieres/{matiere_id}"))
    return db_matieres[matiere_id]


@app.put("/api/v1/matieres/{matiere_id}", tags=["Matières"], summary="Modifier une matière")
def modifier_matiere(matiere_id: int, data: MatiereCreation):
    if matiere_id not in db_matieres:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Matière #{matiere_id} introuvable", f"/api/v1/matieres/{matiere_id}"))
    
    matiere = db_matieres[matiere_id]
    matiere.update({
        "code":        data.code,
        "nom":         data.nom,
        "coefficient": data.coefficient,
        "enseignant":  data.enseignant
    })
    return matiere


@app.delete("/api/v1/matieres/{matiere_id}", tags=["Matières"], status_code=204, summary="Supprimer une matière")
def supprimer_matiere(matiere_id: int):
    if matiere_id not in db_matieres:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Matière #{matiere_id} introuvable", f"/api/v1/matieres/{matiere_id}"))
    del db_matieres[matiere_id]


# ─────────────────────────────────────────────
# ROUTES — NOTES
# ─────────────────────────────────────────────

@app.get("/api/v1/notes", tags=["Notes"], summary="Lister toutes les notes")
def lister_notes(
    etudiantId: Optional[int] = Query(None),
    matiereId:  Optional[int] = Query(None)
):
    notes = list(db_notes.values())
    if etudiantId:
        notes = [n for n in notes if n["etudiantId"] == etudiantId]
    if matiereId:
        notes = [n for n in notes if n["matiereId"] == matiereId]
    return notes


@app.post("/api/v1/notes", tags=["Notes"], status_code=201, summary="Attribuer une note")
def attribuer_note(data: NoteCreation):
    if data.etudiantId not in db_etudiants:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Étudiant #{data.etudiantId} introuvable", "/api/v1/notes"))
    if data.matiereId not in db_matieres:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Matière #{data.matiereId} introuvable", "/api/v1/notes"))

    nid  = nouvel_id("notes")
    note = {
        "id":              nid,
        "etudiantId":      data.etudiantId,
        "matiereId":       data.matiereId,
        "etudiant":        db_etudiants[data.etudiantId],
        "matiere":         db_matieres[data.matiereId],
        "valeur":          data.valeur,
        "type":            data.type,
        "commentaire":     data.commentaire,
        "dateAttribution": datetime.now().isoformat()
    }
    db_notes[nid] = note
    return note


@app.get("/api/v1/notes/statistiques", tags=["Notes"], summary="Statistiques globales des notes")
def statistiques_notes():
    notes = list(db_notes.values())
    if not notes:
        return {
            "totalEtudiants": len(db_etudiants),
            "totalMatieres":  len(db_matieres),
            "totalNotes":     0,
            "moyenneGenerale": 0,
            "parMatiere": []
        }

    moyenne_generale = round(sum(n["valeur"] for n in notes) / len(notes), 2)

    stats_par_matiere = []
    for mid, matiere in db_matieres.items():
        notes_mat = [n["valeur"] for n in notes if n["matiereId"] == mid]
        if notes_mat:
            stats_par_matiere.append({
                "matiere":     matiere["nom"],
                "moyenne":     round(sum(notes_mat) / len(notes_mat), 2),
                "noteMin":     min(notes_mat),
                "noteMax":     max(notes_mat),
                "nbEtudiants": len(notes_mat)
            })

    return {
        "totalEtudiants":  len(db_etudiants),
        "totalMatieres":   len(db_matieres),
        "totalNotes":      len(notes),
        "moyenneGenerale": moyenne_generale,
        "parMatiere":      stats_par_matiere
    }


@app.get("/api/v1/notes/{note_id}", tags=["Notes"], summary="Obtenir une note")
def obtenir_note(note_id: int):
    if note_id not in db_notes:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Note #{note_id} introuvable", f"/api/v1/notes/{note_id}"))
    return db_notes[note_id]


@app.put("/api/v1/notes/{note_id}", tags=["Notes"], summary="Modifier une note")
def modifier_note(note_id: int, data: NoteModification):
    if note_id not in db_notes:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Note #{note_id} introuvable", f"/api/v1/notes/{note_id}"))
    
    note = db_notes[note_id]
    if data.valeur is not None:
        note["valeur"] = data.valeur
    if data.commentaire is not None:
        note["commentaire"] = data.commentaire
    return note


@app.delete("/api/v1/notes/{note_id}", tags=["Notes"], status_code=204, summary="Supprimer une note")
def supprimer_note(note_id: int):
    if note_id not in db_notes:
        raise HTTPException(status_code=404, detail=erreur_rfc7807(404, "Non trouvé", f"Note #{note_id} introuvable", f"/api/v1/notes/{note_id}"))
    del db_notes[note_id]


# ─────────────────────────────────────────────
# Point d'entrée
# ─────────────────────────────────────────────

if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
d