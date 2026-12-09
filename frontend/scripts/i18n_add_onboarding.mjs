// Onboarding-first: a profile step before documents (en/mr/hi). Renumbers the stepper.
import fs from "node:fs";
const set = {
  en: {
    studentNav: { profile: "1. Your profile", profileHint: "Answer what the schemes need", documents: "2. Documents", results: "3. Results", assistant: "4. Ask the assistant" },
    onboarding: {
      title: "Start with your profile",
      body: "Answer a few questions first (about 2 minutes). We then show only the documents that the schemes you may qualify for actually need.",
      start: "Start my profile",
      why: "You can still upload documents now: values read from them fill your profile automatically.",
    },
    profile: { finish: "Save and see my documents" },
  },
  mr: {
    studentNav: { profile: "१. तुमची माहिती", profileHint: "योजनांना लागणारी माहिती भरा", documents: "२. कागदपत्रे", results: "३. निकाल", assistant: "४. सहाय्यकाला विचारा" },
    onboarding: {
      title: "तुमच्या माहितीपासून सुरुवात करा",
      body: "आधी काही प्रश्नांची उत्तरे द्या (सुमारे २ मिनिटे). त्यानंतर तुम्ही पात्र ठरू शकणाऱ्या योजनांना खरोखर लागणारीच कागदपत्रे दाखवली जातील.",
      start: "माझी माहिती भरा",
      why: "तुम्ही आताही कागदपत्रे अपलोड करू शकता: त्यातून वाचलेली माहिती आपोआप भरली जाते.",
    },
    profile: { finish: "जतन करा आणि माझी कागदपत्रे पहा" },
  },
  hi: {
    studentNav: { profile: "1. आपकी प्रोफ़ाइल", profileHint: "योजनाओं के लिए ज़रूरी जानकारी दें", documents: "2. दस्तावेज़", results: "3. परिणाम", assistant: "4. सहायक से पूछें" },
    onboarding: {
      title: "अपनी प्रोफ़ाइल से शुरू करें",
      body: "पहले कुछ प्रश्नों के उत्तर दें (लगभग 2 मिनट)। फिर हम केवल वही दस्तावेज़ दिखाएँगे जिनकी उन योजनाओं को ज़रूरत है जिनके लिए आप पात्र हो सकते हैं।",
      start: "मेरी प्रोफ़ाइल भरें",
      why: "आप अभी भी दस्तावेज़ अपलोड कर सकते हैं: उनसे पढ़े गए मान अपने आप प्रोफ़ाइल में भर जाते हैं।",
    },
    profile: { finish: "सहेजें और मेरे दस्तावेज़ देखें" },
  },
};
for (const lang of ["en", "mr", "hi"]) {
  const path = new URL(`../src/i18n/${lang}.json`, import.meta.url);
  const data = JSON.parse(fs.readFileSync(path, "utf8"));
  for (const [section, values] of Object.entries(set[lang])) data[section] = { ...(data[section] ?? {}), ...values };
  fs.writeFileSync(path, JSON.stringify(data, null, 2) + "\n", "utf8");
}
