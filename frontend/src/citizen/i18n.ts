// Citizen page labels in Marathi, Hindi and English. The agents' replies are already in the
// citizen's language; this covers the page around them. Category and department names stay as
// in the official Category Master.
import { useEffect, useState } from "react";

export type UiLang = "mr" | "hi" | "en";

export const UI_LANGS: { code: UiLang; label: string }[] = [
  { code: "mr", label: "मराठी" },
  { code: "hi", label: "हिंदी" },
  { code: "en", label: "English" },
];

const en = {
  fileTitle: "File a grievance",
  fileHint: "Write or speak in Marathi, Hindi or English. The assistant asks for anything missing.",
  newGrievance: "New grievance",
  tryExample: "Try an example:",
  describe: "Describe the problem…",
  reply: "Reply…",
  send: "Send",
  speak: "🎤 Speak",
  stop: "■ Stop",
  voiceLang: "Voice language",
  micHelp: "Speak your complaint. Your browser turns it into text (Chrome/Edge use their online speech service; Firefox works on this device after a one-time download). You can edit the text before sending.",
  listen: "Listen",
  stopListening: "Stop reading",
  checkBefore: "Please check before submitting",
  aiSuggestion: "AI suggestion",
  fromPastCases: "Matched from past cases",
  problem: "Problem",
  summary: "Summary",
  department: "Department",
  expectedTime: "Expected time",
  days: (n: number) => `${n} days`,
  sensitiveNotice: "🔒 This looks like a sensitive matter. An officer will handle it personally and your identity will be kept confidential.",
  taluka: "Taluka",
  locality: "Village / locality",
  optional: "optional",
  yourName: "Your name",
  phone: "Phone",
  email: "E-mail",
  optionalUpdates: "optional, for updates",
  submitting: "Submitting… (agents are working)",
  confirmSubmit: "Confirm and submit",
  yourId: "Your grievance ID",
  whatDone: (n: number) => `What the system did (${n} steps)`,
  refused: "refused",
  tools: {
    assign_department: "Assigned to department",
    create_work_order: "Work order sent",
    notify_citizen: "Citizen notified",
    request_human_review: "Sent to officer review",
  } as Record<string, string>,
  trackTitle: "Track a grievance",
  grievanceId: "Grievance ID",
  track: "Track",
  refresh: "Refresh",
  isFixed: "Is the problem fixed?",
  resolution: "Resolution",
  yesClose: "Yes, close it",
  stillWrong: "What is still wrong?",
  noDispute: "No, dispute",
  notFixedAfterAll: "Not fixed after all?",
  reopen: "Reopen",
  messages: "Messages to you",
  history: "Status history",
  apiDown: "Could not reach the API.",
  couldNotSubmit: "Could not submit.",
  couldNotLoad: "Could not load.",
  actionFailed: "Action failed.",
  pageLang: "Page language",
  status: {} as Record<string, string>,
};

type Strings = typeof en;

const mr: Strings = {
  fileTitle: "तक्रार नोंदवा",
  fileHint: "मराठी, हिंदी किंवा इंग्रजीत लिहा किंवा बोला. काही माहिती कमी असल्यास सहाय्यक विचारेल.",
  newGrievance: "नवीन तक्रार",
  tryExample: "उदाहरण वापरून पाहा:",
  describe: "समस्या सांगा…",
  reply: "उत्तर लिहा…",
  send: "पाठवा",
  speak: "🎤 बोला",
  stop: "■ थांबा",
  voiceLang: "बोलण्याची भाषा",
  micHelp: "तुमची तक्रार बोलून सांगा. तुमचा ब्राउझर ती मजकुरात बदलतो (Chrome/Edge त्यांची ऑनलाइन सेवा वापरतात; Firefox एकदा डाउनलोड केल्यावर याच उपकरणावर काम करतो). पाठवण्यापूर्वी तुम्ही मजकूर बदलू शकता.",
  listen: "ऐका",
  stopListening: "वाचन थांबवा",
  checkBefore: "पाठवण्यापूर्वी कृपया तपासा",
  aiSuggestion: "AI सूचना",
  fromPastCases: "जुन्या प्रकरणांवरून जुळवले",
  problem: "समस्या",
  summary: "सारांश",
  department: "विभाग",
  expectedTime: "अपेक्षित वेळ",
  days: (n: number) => `${n} दिवस`,
  sensitiveNotice: "🔒 हे संवेदनशील प्रकरण दिसते. एक अधिकारी स्वतः ते हाताळेल आणि तुमची ओळख गोपनीय ठेवली जाईल.",
  taluka: "तालुका",
  locality: "गाव / परिसर",
  optional: "ऐच्छिक",
  yourName: "तुमचे नाव",
  phone: "फोन",
  email: "ई-मेल",
  optionalUpdates: "ऐच्छिक, माहिती मिळवण्यासाठी",
  submitting: "पाठवत आहे… (एजंट काम करत आहेत)",
  confirmSubmit: "पुष्टी करा आणि पाठवा",
  yourId: "तुमचा तक्रार क्रमांक",
  whatDone: (n: number) => `प्रणालीने काय केले (${n} पायऱ्या)`,
  refused: "नाकारले",
  tools: {
    assign_department: "विभागाकडे सोपवले",
    create_work_order: "कार्यादेश पाठवला",
    notify_citizen: "नागरिकाला कळवले",
    request_human_review: "अधिकाऱ्याकडे तपासणीसाठी पाठवले",
  },
  trackTitle: "तक्रारीची स्थिती पाहा",
  grievanceId: "तक्रार क्रमांक",
  track: "पाहा",
  refresh: "पुन्हा तपासा",
  isFixed: "समस्या सुटली का?",
  resolution: "उपाय",
  yesClose: "हो, बंद करा",
  stillWrong: "अजून काय चुकीचे आहे?",
  noDispute: "नाही, आक्षेप घ्या",
  notFixedAfterAll: "समस्या सुटली नाही?",
  reopen: "पुन्हा उघडा",
  messages: "तुमच्यासाठी संदेश",
  history: "स्थितीचा इतिहास",
  apiDown: "सर्व्हरशी संपर्क होऊ शकला नाही.",
  couldNotSubmit: "पाठवता आले नाही.",
  couldNotLoad: "माहिती मिळू शकली नाही.",
  actionFailed: "कृती अयशस्वी झाली.",
  pageLang: "पानाची भाषा",
  status: { Submitted: "नोंदवली", "In Progress": "काम सुरू", Resolved: "सोडवली", Closed: "बंद", Reopened: "पुन्हा उघडली" },
};

const hi: Strings = {
  fileTitle: "शिकायत दर्ज करें",
  fileHint: "मराठी, हिंदी या अंग्रेज़ी में लिखें या बोलें। कोई जानकारी कम हो तो सहायक पूछेगा।",
  newGrievance: "नई शिकायत",
  tryExample: "एक उदाहरण आज़माएँ:",
  describe: "समस्या बताइए…",
  reply: "जवाब लिखें…",
  send: "भेजें",
  speak: "🎤 बोलें",
  stop: "■ रुकें",
  voiceLang: "बोलने की भाषा",
  micHelp: "अपनी शिकायत बोलकर बताइए। आपका ब्राउज़र उसे टेक्स्ट में बदलता है (Chrome/Edge अपनी ऑनलाइन सेवा का उपयोग करते हैं; Firefox एक बार डाउनलोड के बाद इसी डिवाइस पर काम करता है)। भेजने से पहले आप टेक्स्ट बदल सकते हैं।",
  listen: "सुनें",
  stopListening: "पढ़ना बंद करें",
  checkBefore: "भेजने से पहले कृपया जाँच लें",
  aiSuggestion: "AI सुझाव",
  fromPastCases: "पुराने मामलों से मिलाया गया",
  problem: "समस्या",
  summary: "सारांश",
  department: "विभाग",
  expectedTime: "अनुमानित समय",
  days: (n: number) => `${n} दिन`,
  sensitiveNotice: "🔒 यह एक संवेदनशील मामला लगता है। एक अधिकारी स्वयं इसे देखेगा और आपकी पहचान गोपनीय रखी जाएगी।",
  taluka: "तालुका",
  locality: "गाँव / इलाका",
  optional: "वैकल्पिक",
  yourName: "आपका नाम",
  phone: "फ़ोन",
  email: "ई-मेल",
  optionalUpdates: "वैकल्पिक, अपडेट के लिए",
  submitting: "भेजा जा रहा है… (एजेंट काम कर रहे हैं)",
  confirmSubmit: "पुष्टि करें और भेजें",
  yourId: "आपकी शिकायत संख्या",
  whatDone: (n: number) => `सिस्टम ने क्या किया (${n} चरण)`,
  refused: "अस्वीकार",
  tools: {
    assign_department: "विभाग को सौंपा गया",
    create_work_order: "कार्य आदेश भेजा गया",
    notify_citizen: "नागरिक को सूचित किया गया",
    request_human_review: "अधिकारी की जाँच के लिए भेजा गया",
  },
  trackTitle: "शिकायत की स्थिति देखें",
  grievanceId: "शिकायत संख्या",
  track: "देखें",
  refresh: "फिर से देखें",
  isFixed: "क्या समस्या हल हो गई?",
  resolution: "समाधान",
  yesClose: "हाँ, बंद करें",
  stillWrong: "अभी भी क्या गलत है?",
  noDispute: "नहीं, आपत्ति दर्ज करें",
  notFixedAfterAll: "समस्या हल नहीं हुई?",
  reopen: "फिर से खोलें",
  messages: "आपके लिए संदेश",
  history: "स्थिति का इतिहास",
  apiDown: "सर्वर से संपर्क नहीं हो सका।",
  couldNotSubmit: "भेजा नहीं जा सका।",
  couldNotLoad: "जानकारी नहीं मिल सकी।",
  actionFailed: "कार्रवाई विफल रही।",
  pageLang: "पेज की भाषा",
  status: { Submitted: "दर्ज", "In Progress": "कार्य जारी", Resolved: "हल हुई", Closed: "बंद", Reopened: "फिर से खोली गई" },
};

export const STRINGS: Record<UiLang, Strings> = { en, mr, hi };

const KEY = "hf.uiLang";

const isLang = (v: string | null): v is UiLang => v === "mr" || v === "hi" || v === "en";

function initial(): UiLang {
  const fromUrl = new URLSearchParams(location.search).get("lang"); // e.g. /?lang=mr#/ for a shared link
  if (isLang(fromUrl)) return fromUrl;
  const saved = localStorage.getItem(KEY);
  if (isLang(saved)) return saved;
  const nav = (navigator.language || "").toLowerCase();
  return nav.startsWith("mr") ? "mr" : nav.startsWith("hi") ? "hi" : "en";
}

/** Page language, remembered in this browser; also sets <html lang> for screen readers. */
export function useUiLang(): [UiLang, (l: UiLang) => void, Strings] {
  const [lang, setLang] = useState<UiLang>(initial);
  useEffect(() => {
    localStorage.setItem(KEY, lang);
    document.documentElement.lang = lang;
  }, [lang]);
  return [lang, setLang, STRINGS[lang]];
}
