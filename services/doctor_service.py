from datetime import datetime, timedelta
from typing import Iterable, List, Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from config import APPOINTMENT_MINUTES, DATETIME_FORMAT, ROLE_PATIENT
from database.base import SessionLocal
from models import Betegellatas, Doctor, Idopont, Rendelesido, Reszleg, Szakterulet, Szobak, User
from services.auth_service import normalize_taj
from utils.scheduling import generate_slots, overlaps


class ConsultationError(Exception):
    """Hiba rendelési idő létrehozásakor"""


class CareRecordError(Exception):
    """Hiba betegellátás rögzítésekor"""


class PatientLookupError(Exception):
    """Hiba beteg keresésekor"""


CARE_ID_PREFIX = "BE"
CARE_ID_ATTEMPTS = 3



def _get_doctor(db: Session, user_id: int) -> Optional[Doctor]:
    return db.scalar(select(Doctor).where(Doctor.felhasznaloId == user_id))


def _find_conflict(rendelesidok, kezdete: datetime, vege: datetime):
    return next((r for r in rendelesidok if overlaps(kezdete, vege, r.kezdete, r.vege)), None)


def _fmt(r) -> str:
    return f"{r.kezdete.strftime(DATETIME_FORMAT)} - {r.vege.strftime('%H:%M')}"


def _validate_window(doctor: Doctor, kezdete: datetime, vege: datetime,
                     max_paciens: int, now: datetime) -> None:

    if kezdete <= now:
        raise ConsultationError("A rendelési idő kezdete nem lehet a múltban.")
    if vege <= kezdete:
        raise ConsultationError("A rendelés végének a kezdete után kell lennie.")

    slot_count = len(generate_slots(kezdete, vege, APPOINTMENT_MINUTES))
    if slot_count == 0:
        raise ConsultationError(f"A rendelési időnek legalább {APPOINTMENT_MINUTES} percesnek kell lennie.")
    if max_paciens < 1:
        raise ConsultationError("A maximális páciensszámnak legalább 1-nek kell lennie.")
    if max_paciens > slot_count:
        raise ConsultationError(
            f"Ennyi idő alatt legfeljebb {slot_count} páciens fér el "
            f"({APPOINTMENT_MINUTES} perces időpontokkal)."
        )

    conflict = _find_conflict(doctor.rendelesidok, kezdete, vege)
    if conflict is not None:
        raise ConsultationError(f"Már van rendelési időd ekkor: {_fmt(conflict)}.")


def get_profile(user_id: int) -> Optional[dict]:
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            return None
        return {
            "orvosId": doctor.orvosId,
            "nev": doctor.user.nev,
            "TAJ": doctor.user.TAJ,
            "email": doctor.user.email,
            "szakterulet": doctor.szakterulet,
            "szakteruletek": [os.szakterulet.megnevezes for os in doctor.orvos_szakteruletek],
        }


def get_consultation_hours(user_id: int) -> List[dict]:
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            return []
        return [
            {
                "rendelesIdoId": r.rendelesIdoId,
                "kezdete": r.kezdete,
                "vege": r.vege,
                "szoba": r.szoba.szobaszam,
                "reszleg": r.szoba.reszleg.megnevezes,
                "foglalt": len(r.idopontok),
                "max": r.maxPaciens,
            }
            for r in sorted(doctor.rendelesidok, key=lambda r: r.kezdete)
        ]


def get_appointments(user_id: int) -> List[dict]:
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            return []
        rows = [
            {
                "kezdete": i.kezdete,
                "vege": i.vege,
                "beteg_nev": i.beteg.user.nev,
                "beteg_taj": i.beteg.user.TAJ,
                "szoba": r.szoba.szobaszam,
                "diagnozis": i.betegellatas.diagnozis if i.betegellatas else None,
            }
            for r in doctor.rendelesidok
            for i in r.idopontok
        ]
        return sorted(rows, key=lambda row: row["kezdete"])


def get_patient_list(user_id: int, rendelesido_id: int) -> List[dict]:
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            raise ConsultationError("Az orvosi adatlap nem található.")
        rendelesido = db.get(Rendelesido, rendelesido_id)
        if rendelesido is None or rendelesido.orvosId != doctor.orvosId:
            raise ConsultationError("A rendelési idő nem található.")
        rows = [
            {
                "idopontId": i.idopontId,
                "kezdete": i.kezdete,
                "vege": i.vege,
                "beteg_nev": i.beteg.user.nev,
                "beteg_taj": i.beteg.user.TAJ,
                "beteg_telefon": i.beteg.telefonszam,
                "beteg_email": i.beteg.user.email,
                "diagnozis": i.betegellatas.diagnozis if i.betegellatas else None,
            }
            for i in rendelesido.idopontok
        ]
        return sorted(rows, key=lambda row: row["kezdete"])


def get_my_specialties(user_id: int) -> List[dict]:
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            return []
        rows = [
            {"szakteruletId": os.szakterulet.szakteruletId, "megnevezes": os.szakterulet.megnevezes}
            for os in doctor.orvos_szakteruletek
        ]
        return sorted(rows, key=lambda row: row["megnevezes"])


def get_departments_for_specialty(szakterulet_id: int) -> List[dict]:
    with SessionLocal() as db:
        szakterulet = db.get(Szakterulet, szakterulet_id)
        if szakterulet is None:
            return []
        rows = [
            {"reszlegId": sr.reszleg.reszlegId, "megnevezes": sr.reszleg.megnevezes}
            for sr in szakterulet.szakterulet_reszlegek
        ]
        return sorted(rows, key=lambda row: row["megnevezes"])


def check_consultation_window(user_id: int, kezdete: datetime, vege: datetime,
                              max_paciens: int, now: Optional[datetime] = None) -> None:
    now = now or datetime.now()
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            raise ConsultationError("Az orvosi adatlap nem található.")
        _validate_window(doctor, kezdete, vege, max_paciens, now)


def get_free_rooms(reszleg_id: int, kezdete: datetime, vege: datetime) -> List[dict]:
    with SessionLocal() as db:
        reszleg = db.get(Reszleg, reszleg_id)
        if reszleg is None:
            return []
        rows = [
            {"szobaId": s.szobaId, "szobaszam": s.szobaszam, "leiras": s.leiras}
            for s in reszleg.szobak
            if _find_conflict(s.rendelesidok, kezdete, vege) is None
        ]
        return sorted(rows, key=lambda row: row["szobaszam"])


def create_consultation_hour(user_id: int, szoba_id: int, kezdete: datetime, vege: datetime,
                             max_paciens: int, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now()
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            raise ConsultationError("Az orvosi adatlap nem található.")
        _validate_window(doctor, kezdete, vege, max_paciens, now)

        szoba = db.get(Szobak, szoba_id)
        if szoba is None:
            raise ConsultationError("A kiválasztott szoba nem létezik.")

        my_specialties = {os.szakteruletId for os in doctor.orvos_szakteruletek}
        department_specialties = {sr.szakteruletId for sr in szoba.reszleg.szakterulet_reszlegek}
        if not my_specialties & department_specialties:
            raise ConsultationError(
                "Ebben a szobában nem hirdethetsz rendelést: a részleg egyik szakterületedhez sem tartozik."
            )

        conflict = _find_conflict(szoba.rendelesidok, kezdete, vege)
        if conflict is not None:
            raise ConsultationError(f"A(z) {szoba.szobaszam}. szoba ekkor már foglalt: {_fmt(conflict)}.")

        rendelesido = Rendelesido(kezdete=kezdete, vege=vege, maxPaciens=max_paciens,
                                  orvosId=doctor.orvosId, szobaId=szoba.szobaId)
        db.add(rendelesido)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise ConsultationError("A rendelési időt nem sikerült rögzíteni (érvénytelen adatok).")

        return {
            "rendelesIdoId": rendelesido.rendelesIdoId,
            "kezdete": rendelesido.kezdete,
            "vege": rendelesido.vege,
            "maxPaciens": rendelesido.maxPaciens,
            "szoba": szoba.szobaszam,
            "reszleg": szoba.reszleg.megnevezes,
        }


def _start_of_tomorrow(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


def _clean_care_text(label: str, value: Optional[str]) -> str:
    value = " ".join((value or "").split())
    if not value:
        raise CareRecordError(f"{label} megadása kötelező.")
    return value


def _next_care_id(existing_ids: Iterable[str], year: int) -> str:
    """A következő 'BE-ÉÉÉÉ-NNNN' azonosító az adott évben már kiadottak alapján."""
    prefix = f"{CARE_ID_PREFIX}-{year}-"
    highest = 0
    for care_id in existing_ids:
        suffix = care_id[len(prefix):]
        if care_id.startswith(prefix) and suffix.isdigit():
            highest = max(highest, int(suffix))
    return f"{prefix}{highest + 1:04d}"


def get_recordable_appointments(user_id: int, now: Optional[datetime] = None) -> List[dict]:
    """Az orvos mai és múltbeli időpontjai, amelyekhez még nincs betegellátás (legújabb elöl)."""
    now = now or datetime.now()
    limit = _start_of_tomorrow(now)
    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            return []
        rows = [
            {
                "idopontId": i.idopontId,
                "kezdete": i.kezdete,
                "vege": i.vege,
                "beteg_nev": i.beteg.user.nev,
                "beteg_taj": i.beteg.user.TAJ,
                "szoba": r.szoba.szobaszam,
                "reszleg": r.szoba.reszleg.megnevezes,
            }
            for r in doctor.rendelesidok
            for i in r.idopontok
            if i.kezdete < limit and i.betegellatas is None
        ]
        return sorted(rows, key=lambda row: row["kezdete"], reverse=True)


def record_care(user_id: int, idopont_id: int, panasz: str, diagnozis: str, eredmeny: str,
                now: Optional[datetime] = None) -> dict:
    """Betegellátás rögzítése az orvos egy mai vagy múltbeli időpontjához."""
    now = now or datetime.now()
    panasz = _clean_care_text("A panasz", panasz)
    diagnozis = _clean_care_text("A diagnózis", diagnozis)
    eredmeny = _clean_care_text("Az ellátás eredménye", eredmeny)

    with SessionLocal() as db:
        doctor = _get_doctor(db, user_id)
        if doctor is None:
            raise CareRecordError("Az orvosi adatlap nem található.")

        idopont = db.get(Idopont, idopont_id)
        if idopont is None or idopont.rendelesido.orvosId != doctor.orvosId:
            raise CareRecordError("Ez az időpont nem található az időpontjaid között.")
        if idopont.kezdete >= _start_of_tomorrow(now):
            raise CareRecordError("Jövőbeli időponthoz még nem rögzíthető betegellátás.")
        if idopont.betegellatas is not None:
            raise CareRecordError("Ehhez az időponthoz már tartozik betegellátás.")

        prefix = f"{CARE_ID_PREFIX}-{now.year}-"
        for _ in range(CARE_ID_ATTEMPTS):
            existing = db.scalars(
                select(Betegellatas.betegellatasId).where(Betegellatas.betegellatasId.like(f"{prefix}%"))
            ).all()
            care = Betegellatas(
                betegellatasId=_next_care_id(existing, now.year),
                panasz=panasz, diagnozis=diagnozis, eredmeny=eredmeny,
                idopontId=idopont_id,
            )
            db.add(care)
            try:
                db.commit()
            except IntegrityError:
                db.rollback()
                # Vagy közben más rögzítette ugyanehhez az időponthoz, vagy az azonosító ütközött.
                already = db.scalar(
                    select(Betegellatas.betegellatasId).where(Betegellatas.idopontId == idopont_id)
                )
                if already is not None:
                    raise CareRecordError("Ehhez az időponthoz már tartozik betegellátás.")
                continue

            return {
                "betegellatasId": care.betegellatasId,
                "kezdete": idopont.kezdete,
                "vege": idopont.vege,
                "beteg_nev": idopont.beteg.user.nev,
                "panasz": care.panasz,
                "diagnozis": care.diagnozis,
                "eredmeny": care.eredmeny,
            }
        raise CareRecordError("A betegellátást nem sikerült rögzíteni, kérlek próbáld újra.")


def get_patient_history(user_id: int, taj: str) -> dict:
    """A TAJ szám alapján megkeresett beteg korábbi ellátásai (legújabb elöl)."""
    taj = normalize_taj(taj or "")
    with SessionLocal() as db:
        if _get_doctor(db, user_id) is None:
            raise PatientLookupError("Az orvosi adatlap nem található.")
        if len(taj) != 9:
            raise PatientLookupError("A TAJ számnak pontosan 9 számjegyből kell állnia.")
        user = db.scalar(select(User).where(User.TAJ == taj, User.szerep == ROLE_PATIENT))
        if user is None or user.patient is None:
            raise PatientLookupError("Nem található beteg ezzel a TAJ számmal.")

        rows = []
        for i in user.patient.idopontok:
            care = i.betegellatas
            if care is None:
                continue
            r = i.rendelesido
            rows.append({
                "betegellatasId": care.betegellatasId,
                "kezdete": i.kezdete,
                "vege": i.vege,
                "orvos_nev": r.orvos.user.nev,
                "szakterulet": r.orvos.szakterulet,
                "szoba": r.szoba.szobaszam,
                "reszleg": r.szoba.reszleg.megnevezes,
                "panasz": care.panasz,
                "diagnozis": care.diagnozis,
                "eredmeny": care.eredmeny,
            })
        rows.sort(key=lambda row: row["kezdete"], reverse=True)
        return {"betegId": user.patient.betegId, "nev": user.nev, "TAJ": user.TAJ, "ellatasok": rows}