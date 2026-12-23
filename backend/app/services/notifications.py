"""Citizen notifications. Templates in Marathi, Hindi and English.

Every message is stored in-app (the tracking page shows it). Channels on top:
- e-mail: sent over SMTP when SMTP_HOST is set and the citizen gave an address. Locally that
  is Mailpit, a test inbox (http://127.0.0.1:8025): nothing reaches a real mailbox.
- WhatsApp: simulated only. Recorded as "whatsapp(simulated)" when a phone number exists;
  nothing is sent.
"""

import logging
import smtplib
from email.message import EmailMessage

from sqlmodel import Session

from app.config import get_settings

from app import audit
from app.models import Citizen, Grievance, Notification
from app.schemas import ActorFields

TEMPLATES: dict[str, dict[str, str]] = {
    "ack_routed": {
        "en": "Your grievance {id} is registered and sent to {dept}. Expected resolution within {sla} days.",
        "mr": "तुमची तक्रार {id} नोंदवली आहे आणि {dept} कडे पाठवली आहे. अपेक्षित कालावधी: {sla} दिवस.",
        "hi": "आपकी शिकायत {id} दर्ज हो गई है और {dept} को भेजी गई है। अपेक्षित समय: {sla} दिन।",
    },
    "ack_review": {
        "en": "Your grievance {id} is registered. An officer will review it personally.",
        "mr": "तुमची तक्रार {id} नोंदवली आहे. एक अधिकारी ती स्वतः तपासेल.",
        "hi": "आपकी शिकायत {id} दर्ज हो गई है। एक अधिकारी स्वयं इसकी समीक्षा करेगा।",
    },
    "ack_review_private": {
        "en": "Your grievance {id} is registered. An officer will review it personally, and your identity is kept confidential.",
        "mr": "तुमची तक्रार {id} नोंदवली आहे. एक अधिकारी ती स्वतः तपासेल. तुमची ओळख गोपनीय ठेवली जाईल.",
        "hi": "आपकी शिकायत {id} दर्ज हो गई है। एक अधिकारी स्वयं इसकी समीक्षा करेगा। आपकी पहचान गोपनीय रखी जाएगी।",
    },
    "In Progress": {
        "en": "Work has started on your grievance {id} ({dept}).",
        "mr": "तुमच्या तक्रारी {id} वर काम सुरू झाले आहे ({dept}).",
        "hi": "आपकी शिकायत {id} पर काम शुरू हो गया है ({dept})।",
    },
    "Resolved": {
        "en": "Your grievance {id} is marked resolved: {note} Please confirm if the problem is fixed, or dispute it.",
        "mr": "तुमची तक्रार {id} सोडवल्याची नोंद झाली आहे: {note} समस्या सुटली असल्यास पुष्टी करा, अन्यथा आक्षेप नोंदवा.",
        "hi": "आपकी शिकायत {id} के समाधान की सूचना: {note} समस्या ठीक हो गई हो तो पुष्टि करें, नहीं तो आपत्ति दर्ज करें।",
    },
    "Closed": {
        "en": "Your grievance {id} is closed. Thank you.",
        "mr": "तुमची तक्रार {id} बंद करण्यात आली आहे. धन्यवाद.",
        "hi": "आपकी शिकायत {id} बंद कर दी गई है। धन्यवाद।",
    },
    "linked": {
        "en": "Your grievance {id} is linked to incident {group} together with {n} other report(s) of the same problem. You keep your own ID and will get every update.",
        "mr": "तुमची तक्रार {id} त्याच समस्येच्या इतर {n} तक्रारींसोबत {group} या घटनेशी जोडली आहे. तुमचा क्रमांक तसाच राहील आणि प्रत्येक अपडेट तुम्हाला मिळेल.",
        "hi": "आपकी शिकायत {id} उसी समस्या की {n} अन्य शिकायतों के साथ घटना {group} से जोड़ी गई है। आपका नंबर वही रहेगा और हर अपडेट आपको मिलेगा।",
    },
    "Reopened": {
        "en": "Your grievance {id} has been reopened and escalated to a senior officer.",
        "mr": "तुमची तक्रार {id} पुन्हा उघडली आहे आणि वरिष्ठ अधिकाऱ्यांकडे पाठवली आहे.",
        "hi": "आपकी शिकायत {id} फिर से खोली गई है और वरिष्ठ अधिकारी को भेजी गई है।",
    },
}

log = logging.getLogger(__name__)

SYSTEM = ActorFields.model_construct(
    actor="SYSTEM", model=None, confidence=None, reasoning=None, agent_name="notifier", actor_ref=None, trace_id=None,
)


def language_for(session: Session, g: Grievance) -> str:
    c = session.get(Citizen, g.citizen_id) if g.citizen_id else None
    lang = (c.preferred_language if c and c.preferred_language else None) or g.language or "en"
    return lang if lang in ("en", "mr", "hi") else "en"


def render(key: str, lang: str, **values) -> str:
    t = TEMPLATES[key]
    return t.get(lang, t["en"]).format(**values)


def send(
    session: Session, g: Grievance, message: str, who: ActorFields = SYSTEM, *,
    language: str | None = None, action: str = "notify_citizen",
) -> Notification:
    """Store a notification, copy it to the citizen's channels, and audit it. The caller commits."""
    citizen = session.get(Citizen, g.citizen_id) if g.citizen_id else None
    channels, status = ["in_app"], "STORED"
    if citizen and citizen.email and get_settings().smtp_host:
        ok = _email(citizen.email, g.id, message)
        channels.append("email" if ok else "email(failed)")
        status = "SENT" if ok else "EMAIL_FAILED"
    if citizen and citizen.phone:
        channels.append("whatsapp(simulated)")
    n = Notification(
        grievance_id=g.id, language=language or language_for(session, g), message=message, actor=who.actor,
        channel=",".join(channels), status=status,
    )
    session.add(n)
    audit.record(session, who, action, g.id, reasoning=who.reasoning or f"Notified citizen: {message[:120]}")
    return n


def status_changed(session: Session, g: Grievance, dept_name: str, note: str | None) -> Notification | None:
    if g.status not in TEMPLATES:
        return None
    lang = language_for(session, g)
    text = render(g.status, lang, id=g.id, dept=dept_name, note=(note or "").strip())
    return send(session, g, text, language=lang, action=f"notify_citizen:{g.status}")


def _email(to: str, grievance_id: str, body: str) -> bool:
    s = get_settings()
    msg = EmailMessage()
    msg["From"], msg["To"] = s.smtp_from, to
    msg["Subject"] = f"Grievance {grievance_id}: update (synthetic demo)"
    msg.set_content(f"{body}\n\n-- District grievance redressal (synthetic demo; not an official message)")
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=5) as smtp:
            smtp.send_message(msg)
        return True
    except (OSError, smtplib.SMTPException) as e:
        log.warning("E-mail to citizen failed for %s: %s", grievance_id, type(e).__name__)
        return False
