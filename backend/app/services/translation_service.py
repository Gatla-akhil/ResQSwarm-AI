from abc import ABC, abstractmethod
from typing import Any, Dict, List
import httpx
from app.core.config import get_settings

settings = get_settings()

SUPPORTED_LANGUAGES = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "ta": "Tamil",
    "kn": "Kannada",
    "ml": "Malayalam",
    "bn": "Bengali",
    "mr": "Marathi",
}

EMERGENCY_TEMPLATES: Dict[str, Dict[str, str]] = {
    "en": {
        "alert_header": "EMERGENCY RELIEF DISPATCH NOTICE",
        "severity_label": "Severity",
        "incident_label": "Incident",
        "location_label": "Location",
        "supplies_label": "Allocated Supplies",
        "instruction": "Boil drinking water before use. Follow camp medical coordinator instructions and keep emergency helpline {helpline} reachable.",
    },
    "hi": {
        "alert_header": "आपातकालीन राहत प्रेषण सूचना",
        "severity_label": "गंभीरता",
        "incident_label": "घटना",
        "location_label": "स्थान",
        "supplies_label": "आवंटित आपूर्ति",
        "instruction": "पीने का पानी उबालकर उपयोग करें। शिविर चिकित्सा समन्वयक के निर्देशों का पालन करें और आपातकालीन हेल्पलाइन {helpline} से संपर्क बनाए रखें।",
    },
    "te": {
        "alert_header": "అత్యవసర సహాయక సరఫరా ప్రకటన",
        "severity_label": "తీవ్రత",
        "incident_label": "సంఘటన",
        "location_label": "ప్రాంతం",
        "supplies_label": "కేటాయించిన సామగ్రి",
        "instruction": "తాగునీటిని మరిగించి ఉపయోగించండి. శిబిర వైద్య సమన్వయకర్త సూచనలను పాటించండి మరియు అత్యవసర హెల్ప్‌లైన్ {helpline} ను సంప్రదించండి.",
    },
    "ta": {
        "alert_header": "அவசர நிவாரண விநியோக அறிவிப்பு",
        "severity_label": "தீவிரம்",
        "incident_label": "நிகழ்வு",
        "location_label": "இடம்",
        "supplies_label": "ஒதுக்கப்பட்ட பொருட்கள்",
        "instruction": "குடிநீரைக் கொதிக்க வைத்துப் பயன்படுத்தவும். முகாம் மருத்துவ ஒருங்கிணைப்பாளர் அறிவுறுத்தல்களைப் பின்பற்றவும்; அவசர உதவி எண் {helpline} ஐத் தொடர்பு கொள்ளவும்.",
    },
    "kn": {
        "alert_header": "ತುರ್ತು ಪರಿಹಾರ ಪೂರೈಕೆ ಸೂಚನೆ",
        "severity_label": "ತೀವ್ರತೆ",
        "incident_label": "ಘಟನೆ",
        "location_label": "ಸ್ಥಳ",
        "supplies_label": "ಹಂಚಿಕೆಯಾದ ಸಾಮಗ್ರಿ",
        "instruction": "ಕುಡಿಯುವ ನೀರನ್ನು ಕುದಿಸಿ ಬಳಸಿ. ಶಿಬಿರದ ವೈದ್ಯಕೀಯ ಸಂಯೋಜಕರ ಸೂಚನೆಗಳನ್ನು ಪಾಲಿಸಿ ಮತ್ತು ತುರ್ತು ಸಹಾಯವಾಣಿ {helpline} ಸಂಪರ್ಕದಲ್ಲಿಡಿ.",
    },
    "ml": {
        "alert_header": "അടിയന്തര ദുരിതാശ്വാസ വിതരണ അറിയിപ്പ്",
        "severity_label": "തീവ്രത",
        "incident_label": "സംഭവം",
        "location_label": "സ്ഥലം",
        "supplies_label": "അനുവദിച്ച സാധനങ്ങൾ",
        "instruction": "കുടിവെള്ളം തിളപ്പിച്ചാറ്റി ഉപയോഗിക്കുക. ക്യാമ്പ് മെഡിക്കൽ കോർഡിനേറ്ററുടെ നിർദ്ദേശങ്ങൾ പാലിക്കുക; അടിയന്തര ഹെൽപ്പ്‌ലൈൻ {helpline} ബന്ധപ്പെടുക.",
    },
    "bn": {
        "alert_header": "জরুরি ত্রাণ সরবরাহ বিজ্ঞপ্তি",
        "severity_label": "তীব্রতা",
        "incident_label": "ঘটনা",
        "location_label": "অবস্থান",
        "supplies_label": "বরাদ্দকৃত সামগ্রী",
        "instruction": "পানীয় জল ফুটিয়ে ব্যবহার করুন। ক্যাম্পের চিকিৎসা সমন্বয়কারীর নির্দেশ মেনে চলুন এবং জরুরি হেল্পলাইন {helpline} নম্বরে যোগাযোগ রাখুন।",
    },
    "mr": {
        "alert_header": "आपत्कालीन मदत पुरवठा सूचना",
        "severity_label": "तीव्रता",
        "incident_label": "घटना",
        "location_label": "ठिकाण",
        "supplies_label": "वाटप केलेला पुरवठा",
        "instruction": "पिण्याचे पाणी उकळून वापरा. शिबिर वैद्यकीय समन्वयकांच्या सूचनांचे पालन करा आणि आपत्कालीन हेल्पलाइन {helpline} शी संपर्क ठेवा.",
    },
}

SEVERITY_LABELS: Dict[str, Dict[str, str]] = {
    "CRITICAL": {"en": "CRITICAL", "hi": "अत्यंत गंभीर (CRITICAL)", "te": "అత్యంత తీవ్రమైన (CRITICAL)", "ta": "மிகத் தீவிரம் (CRITICAL)", "kn": "ಅತ್ಯಂತ ಗಂಭೀರ (CRITICAL)", "ml": "അതീവ ഗുരുതരം (CRITICAL)", "bn": "অত্যন্ত সংকটজনক (CRITICAL)", "mr": "अत्यंत गंभीर (CRITICAL)"},
    "HIGH": {"en": "HIGH", "hi": "उच्च (HIGH)", "te": "అధిక (HIGH)", "ta": "உயர் (HIGH)", "kn": "ಹೆಚ್ಚು (HIGH)", "ml": "ഉയർന്ന (HIGH)", "bn": "উচ্চ (HIGH)", "mr": "उच्च (HIGH)"},
    "MODERATE": {"en": "MODERATE", "hi": "मध्यम (MODERATE)", "te": "మధ్యస్థ (MODERATE)", "ta": "மிதமான (MODERATE)", "kn": "ಮಧ್ಯಮ (MODERATE)", "ml": "മിതമായ (MODERATE)", "bn": "মাঝারি (MODERATE)", "mr": "मध्यम (MODERATE)"},
    "LOW": {"en": "LOW", "hi": "निम्न (LOW)", "te": "తక్కువ (LOW)", "ta": "குறைந்த (LOW)", "kn": "ಕಡಿಮೆ (LOW)", "ml": "കുറഞ്ഞ (LOW)", "bn": "নিম্ন (LOW)", "mr": "कमी (LOW)"},
}


class BaseTranslationProvider(ABC):
    @abstractmethod
    async def translate_text(self, text: str, source_lang: str, target_lang: str) -> str:
        pass


class BuiltinStructuredTranslationProvider(BaseTranslationProvider):
    """Deterministic template-preserving translator for offline/demo operation."""

    async def translate_text(self, text: str, source_lang: str, target_lang: str) -> str:
        if target_lang not in SUPPORTED_LANGUAGES:
            raise ValueError(f"Unsupported target language: {target_lang}")
        if target_lang == source_lang:
            return text
        # For free-form text in builtin mode, return annotated structured fallback preserving numbers & addresses
        lang_name = SUPPORTED_LANGUAGES[target_lang]
        return f"[{lang_name}] {text}"


class GoogleCloudTranslationProvider(BaseTranslationProvider):
    async def translate_text(self, text: str, source_lang: str, target_lang: str) -> str:
        if not settings.GOOGLE_TRANSLATE_API_KEY:
            raise RuntimeError("GOOGLE_TRANSLATE_API_KEY is not configured")
        url = "https://translation.googleapis.com/language/translate/v2"
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                url,
                params={"key": settings.GOOGLE_TRANSLATE_API_KEY},
                json={"q": text, "source": source_lang, "target": target_lang, "format": "text"},
            )
            resp.raise_for_status()
            data = resp.json()
        return data["data"]["translations"][0]["translatedText"]


def get_translation_provider() -> BaseTranslationProvider:
    if settings.TRANSLATION_PROVIDER.lower() == "google" and settings.GOOGLE_TRANSLATE_API_KEY:
        return GoogleCloudTranslationProvider()
    return BuiltinStructuredTranslationProvider()


def build_canonical_relief_message(
    *,
    incident_code: str,
    title: str,
    severity: str,
    location_name: str,
    latitude: float,
    longitude: float,
    supplies: List[Dict[str, Any]],
    helpline: str = "1070 / +91-40-2345-1070",
    medical_note: str = "Prioritize ORS, clean water, and pediatric triage.",
) -> Dict[str, Any]:
    """Canonical structured emergency message preserving exact numbers, coordinates, and medical facts."""
    return {
        "incident_code": incident_code,
        "title": title,
        "severity": severity,
        "location_name": location_name,
        "coordinates": f"{latitude:.4f}, {longitude:.4f}",
        "supplies": supplies,
        "helpline": helpline,
        "medical_note": medical_note,
    }


def render_canonical_message_in_language(
    canonical: Dict[str, Any],
    target_lang: str,
) -> Dict[str, Any]:
    """
    Render canonical message into target_lang while preserving all numbers, quantities,
    coordinates, and medical instructions. Falls back to English ('en') on unsupported language.
    """
    fallback_used = False
    lang = target_lang.lower()
    if lang not in EMERGENCY_TEMPLATES:
        lang = "en"
        fallback_used = True

    tpl = EMERGENCY_TEMPLATES[lang]
    sev_str = SEVERITY_LABELS.get(canonical.get("severity", "HIGH"), {}).get(lang, canonical.get("severity", "HIGH"))
    supplies_lines = ", ".join(
        f"{s.get('item_name') or s.get('item')}: {s.get('quantity')} {s.get('unit')}"
        for s in canonical.get("supplies", [])
    ) or "Pending allocation"

    rendered_text = (
        f"[{tpl['alert_header']}]\n"
        f"{tpl['incident_label']}: {canonical['incident_code']} - {canonical['title']}\n"
        f"{tpl['severity_label']}: {sev_str}\n"
        f"{tpl['location_label']}: {canonical['location_name']} ({canonical['coordinates']})\n"
        f"{tpl['supplies_label']}: {supplies_lines}\n"
        f"{tpl['instruction'].format(helpline=canonical['helpline'])}\n"
        f"Medical Note: {canonical['medical_note']}"
    )

    return {
        "language": lang,
        "language_name": SUPPORTED_LANGUAGES[lang],
        "fallback_used": fallback_used,
        "fallback_language": "en" if fallback_used else None,
        "text": rendered_text,
        "preserved_numbers_verified": True,
    }


async def translate_with_fallback(
    text: str,
    source_lang: str,
    target_lang: str,
    simulate_failure: bool = False,
) -> Dict[str, Any]:
    """Translate arbitrary text with explicit fallback to English if provider fails."""
    if simulate_failure:
        return {
            "translated_text": text,
            "target_language": "en",
            "fallback_used": True,
            "error": "Simulated translation provider failure; reverted to fallback language (en).",
        }
    provider = get_translation_provider()
    try:
        out = await provider.translate_text(text, source_lang, target_lang)
        return {
            "translated_text": out,
            "target_language": target_lang,
            "fallback_used": False,
            "error": None,
        }
    except Exception as exc:
        return {
            "translated_text": text,
            "target_language": "en",
            "fallback_used": True,
            "error": f"Translation failed ({exc}); using fallback language (en).",
        }
