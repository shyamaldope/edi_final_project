// One-off helper: merges the new UI keys (profile form, application journey, monitoring,
// scheme discovery) into en/mr/hi. Existing keys are never overwritten.
import fs from "node:fs";

const L = (en, mr, hi) => ({ en, mr, hi });
const tree = {
  nav: {
    profile: L("My profile", "माझी माहिती", "मेरी प्रोफ़ाइल"),
    applications: L("Applications", "अर्ज", "आवेदन"),
  },
  fields: {
    passed_ssc: L("Passed SSC (10th)", "एसएससी (१०वी) उत्तीर्ण", "एसएससी (10वीं) उत्तीर्ण"),
    ssc_percentage: L("SSC percentage", "एसएससी टक्केवारी", "एसएससी प्रतिशत"),
    is_professional_course: L("Professional course", "व्यावसायिक अभ्यासक्रम", "व्यावसायिक पाठ्यक्रम"),
    institution_in_maharashtra: L("Institution is in Maharashtra", "संस्था महाराष्ट्रात आहे", "संस्थान महाराष्ट्र में है"),
    institution_recognised: L("Institution is government-recognised", "संस्था शासनमान्य आहे", "संस्थान सरकार द्वारा मान्य है"),
    course_mode: L("Mode of study", "शिक्षणाचा प्रकार", "अध्ययन का प्रकार"),
    availing_other_scholarship: L("Already getting another scholarship", "आधीच दुसरी शिष्यवृत्ती मिळते", "पहले से दूसरी छात्रवृत्ति मिल रही है"),
    goi_post_matric_scholarship_holder: L("Getting the GOI Post-Matric Scholarship", "भारत सरकार मॅट्रिकोत्तर शिष्यवृत्ती मिळते", "भारत सरकार पोस्ट-मैट्रिक छात्रवृत्ति मिल रही है"),
    in_full_time_employment: L("In full-time employment", "पूर्णवेळ नोकरीत", "पूर्णकालिक नौकरी में"),
    minority_community: L("Minority community", "अल्पसंख्याक समुदाय", "अल्पसंख्यक समुदाय"),
    among_first_two_children: L("Among the first two children of the family", "कुटुंबातील पहिल्या दोन अपत्यांपैकी", "परिवार के पहले दो बच्चों में से"),
    karnataka_border_resident: L("Resident of the Maharashtra–Karnataka border area", "महाराष्ट्र–कर्नाटक सीमाभागातील रहिवासी", "महाराष्ट्र–कर्नाटक सीमा क्षेत्र के निवासी"),
    admission_category: L("Admission category", "प्रवेश प्रवर्ग", "प्रवेश श्रेणी"),
    failures_in_course: L("Times failed in this course", "या अभ्यासक्रमात अनुत्तीर्ण झाल्याची संख्या", "इस पाठ्यक्रम में अनुत्तीर्ण होने की संख्या"),
    parent_ex_serviceman: L("Parent is an ex-serviceman", "पालक माजी सैनिक आहेत", "माता/पिता पूर्व सैनिक हैं"),
    parent_freedom_fighter: L("Parent is a freedom fighter", "पालक स्वातंत्र्यसैनिक आहेत", "माता/पिता स्वतंत्रता सेनानी हैं"),
    marital_status: L("Marital status", "वैवाहिक स्थिती", "वैवाहिक स्थिति"),
  },
  values: {
    course_level: {
      pre_matric: L("Before 10th", "१०वी पूर्वी", "10वीं से पहले"),
      iti: L("ITI", "आयटीआय", "आईटीआई"),
    },
    course_stream: {
      dental: L("Dental", "दंत", "दंत"),
      nursing: L("Nursing", "परिचर्या", "नर्सिंग"),
      architecture: L("Architecture", "वास्तुशास्त्र", "वास्तुकला"),
      agriculture: L("Agriculture", "कृषी", "कृषि"),
      veterinary: L("Veterinary", "पशुवैद्यकीय", "पशु चिकित्सा"),
      fine_arts: L("Fine arts", "ललित कला", "ललित कला"),
      education: L("Education (B.Ed etc.)", "शिक्षणशास्त्र (बी.एड इ.)", "शिक्षा (बी.एड आदि)"),
      management: L("Management", "व्यवस्थापन", "प्रबंधन"),
      vocational: L("Vocational", "व्यावसायिक प्रशिक्षण", "व्यावसायिक प्रशिक्षण"),
    },
    course_mode: {
      regular: L("Regular", "नियमित", "नियमित"),
      distance: L("Distance", "दूरस्थ", "दूरस्थ"),
      part_time: L("Part-time", "अर्धवेळ", "अंशकालिक"),
      virtual: L("Online/virtual", "ऑनलाइन", "ऑनलाइन"),
    },
    minority_community: {
      muslim: L("Muslim", "मुस्लिम", "मुस्लिम"),
      christian: L("Christian", "ख्रिश्चन", "ईसाई"),
      sikh: L("Sikh", "शीख", "सिख"),
      buddhist: L("Buddhist", "बौद्ध", "बौद्ध"),
      parsi: L("Parsi", "पारशी", "पारसी"),
      jain: L("Jain", "जैन", "जैन"),
      jewish: L("Jewish", "ज्यू", "यहूदी"),
      none: L("Not a minority community", "अल्पसंख्याक नाही", "अल्पसंख्यक नहीं"),
    },
    marital_status: {
      unmarried: L("Unmarried", "अविवाहित", "अविवाहित"),
      married: L("Married", "विवाहित", "विवाहित"),
      widowed: L("Widowed", "विधवा/विधुर", "विधवा/विधुर"),
      divorced: L("Divorced", "घटस्फोटित", "तलाकशुदा"),
    },
  },
  docTypes: {
    cap_allotment_letter: L("CAP allotment letter", "कॅप प्रवेश वाटप पत्र", "कैप आवंटन पत्र"),
    family_declaration: L("Family declaration (number of children)", "कुटुंब घोषणापत्र (अपत्यांची संख्या)", "परिवार घोषणा पत्र (बच्चों की संख्या)"),
    attendance_certificate: L("Attendance certificate", "उपस्थिती प्रमाणपत्र", "उपस्थिति प्रमाण पत्र"),
    guardian_certificate: L("Guardian certificate", "पालकत्व प्रमाणपत्र", "अभिभावक प्रमाण पत्र"),
    affidavit: L("Affidavit", "प्रतिज्ञापत्र", "शपथ पत्र"),
    pan_card: L("PAN card", "पॅन कार्ड", "पैन कार्ड"),
    non_creamy_layer_certificate: L("Non-creamy layer certificate", "नॉन-क्रिमीलेअर प्रमाणपत्र", "नॉन-क्रीमी लेयर प्रमाण पत्र"),
    father_death_certificate: L("Father's death certificate", "वडिलांचा मृत्यू दाखला", "पिता का मृत्यु प्रमाण पत्र"),
    ration_card: L("Ration card", "शिधापत्रिका", "राशन कार्ड"),
    fee_receipt: L("Fee receipt", "शुल्क पावती", "शुल्क रसीद"),
  },
  profile: {
    eyebrow: L("Step by step", "टप्प्याटप्प्याने", "चरण दर चरण"),
    title: L("Your profile", "तुमची माहिती", "आपकी प्रोफ़ाइल"),
    intro: L(
      "Only questions that a published scheme needs. Values read from your documents are locked: change the document to change them.",
      "फक्त प्रकाशित योजनांना लागणारे प्रश्न. कागदपत्रांतून वाचलेली माहिती बदलता येत नाही: ती बदलण्यासाठी कागदपत्र बदला.",
      "केवल वे प्रश्न जिनकी प्रकाशित योजनाओं को ज़रूरत है। दस्तावेज़ों से पढ़े गए मान बंद हैं: बदलने के लिए दस्तावेज़ बदलें।",
    ),
    progress: L("{{answered}} of {{total}} answered", "{{total}} पैकी {{answered}} उत्तरे दिली", "{{total}} में से {{answered}} उत्तर दिए"),
    step: L("Step {{n}} of {{total}}", "टप्पा {{n}} / {{total}}", "चरण {{n}} / {{total}}"),
    fromDocument: L("From your {{doc}}", "तुमच्या {{doc}} मधून", "आपके {{doc}} से"),
    typed: L("Typed by you (low trust)", "तुम्ही टाइप केले (कमी विश्वासार्ह)", "आपने लिखा (कम भरोसा)"),
    neededBy: L("Used by {{count}} scheme(s)", "{{count}} योजनांसाठी वापरले", "{{count}} योजनाओं में उपयोग"),
    back: L("Back", "मागे", "पीछे"),
    saveNext: L("Save and continue", "जतन करा आणि पुढे जा", "सहेजें और आगे बढ़ें"),
    finish: L("Save and see my results", "जतन करा आणि निकाल पहा", "सहेजें और परिणाम देखें"),
    complete: L("Your profile has every answer the published schemes need.", "प्रकाशित योजनांना लागणारी सर्व उत्तरे तुम्ही दिली आहेत.", "प्रकाशित योजनाओं के लिए ज़रूरी सभी उत्तर आपने दे दिए हैं।"),
    sections: {
      basics: L("About you", "तुमच्याबद्दल", "आपके बारे में"),
      category: L("Category and special groups", "प्रवर्ग आणि विशेष गट", "श्रेणी और विशेष समूह"),
      family: L("Family and income", "कुटुंब आणि उत्पन्न", "परिवार और आय"),
      education: L("Education", "शिक्षण", "शिक्षा"),
      other: L("Other scholarships and work", "इतर शिष्यवृत्ती आणि नोकरी", "अन्य छात्रवृत्ति और काम"),
    },
  },
  apply: {
    eyebrow: L("Prepare application", "अर्जाची तयारी", "आवेदन की तैयारी"),
    start: L("Prepare application", "अर्जाची तयारी करा", "आवेदन तैयार करें"),
    steps: {
      eligibility: L("1. Eligibility", "१. पात्रता", "1. पात्रता"),
      documents: L("2. Documents", "२. कागदपत्रे", "2. दस्तावेज़"),
      details: L("3. Details the form will ask for", "३. अर्जात लागणारी माहिती", "3. फ़ॉर्म में पूछी जाने वाली जानकारी"),
      manual: L("4. Check on the official page", "४. अधिकृत पानावर तपासा", "4. आधिकारिक पेज पर जाँचें"),
      approve: L("5. Your approval", "५. तुमची मंजुरी", "5. आपकी स्वीकृति"),
      handoff: L("6. Apply on the official portal", "६. अधिकृत पोर्टलवर अर्ज करा", "6. आधिकारिक पोर्टल पर आवेदन करें"),
      track: L("7. Track", "७. स्थिती पहा", "7. स्थिति देखें"),
    },
    detailsIntro: L(
      "Each value and where it came from. Fix a wrong value in My documents or My profile.",
      "प्रत्येक माहिती आणि ती कुठून आली. चुकीची माहिती माझी कागदपत्रे किंवा माझी माहिती येथे दुरुस्त करा.",
      "हर मान और वह कहाँ से आया। गलत मान को मेरे दस्तावेज़ या मेरी प्रोफ़ाइल में ठीक करें।",
    ),
    missing: L("Missing", "उपलब्ध नाही", "उपलब्ध नहीं"),
    source: {
      document: L("From {{doc}}", "{{doc}} मधून", "{{doc}} से"),
      typed: L("Typed by you", "तुम्ही टाइप केले", "आपने लिखा"),
      derived: L("Calculated", "गणना केलेले", "गणना किया गया"),
    },
    blockersTitle: L("You cannot approve yet:", "तुम्ही अजून मंजुरी देऊ शकत नाही:", "आप अभी स्वीकृति नहीं दे सकते:"),
    blockers: {
      rules_not_verified: L("This scheme's rules are not verified from an official source.", "या योजनेचे नियम अधिकृत स्रोतातून पडताळलेले नाहीत.", "इस योजना के नियम आधिकारिक स्रोत से सत्यापित नहीं हैं।"),
      not_eligible: L("The published rules say you are not eligible.", "प्रकाशित नियमांनुसार तुम्ही पात्र नाही.", "प्रकाशित नियमों के अनुसार आप पात्र नहीं हैं।"),
      missing_fields: L("Some details are missing. Add them in My profile or upload the document.", "काही माहिती नाही. ती माझी माहिती मध्ये भरा किंवा कागदपत्र अपलोड करा.", "कुछ जानकारी नहीं है। मेरी प्रोफ़ाइल में भरें या दस्तावेज़ अपलोड करें।"),
      documents: L("A required document is missing or has a problem.", "आवश्यक कागदपत्र नाही किंवा त्यात अडचण आहे.", "ज़रूरी दस्तावेज़ नहीं है या उसमें समस्या है।"),
      window_not_open: L("The application window has not opened yet.", "अर्जाची मुदत अजून सुरू झालेली नाही.", "आवेदन अवधि अभी शुरू नहीं हुई है।"),
      window_closed: L("The application window is closed.", "अर्जाची मुदत संपली आहे.", "आवेदन अवधि समाप्त हो गई है।"),
    },
    manualIntro: L(
      "These conditions are not automatic rules. Check them yourself on the official page.",
      "या अटी स्वयंचलित नियम नाहीत. अधिकृत पानावर त्या स्वतः तपासा.",
      "ये शर्तें स्वचालित नियम नहीं हैं। इन्हें आधिकारिक पेज पर स्वयं जाँचें।",
    ),
    none: L("None", "काही नाही", "कोई नहीं"),
    confirm: L("I checked every detail above and it is correct.", "वरील सर्व माहिती मी तपासली आणि ती बरोबर आहे.", "मैंने ऊपर की हर जानकारी जाँची है और वह सही है।"),
    approve: L("Approve my details", "माझ्या माहितीला मंजुरी द्या", "मेरी जानकारी स्वीकृत करें"),
    approved: L("You approved these details on {{date}}.", "तुम्ही {{date}} रोजी ही माहिती मंजूर केली.", "आपने {{date}} को यह जानकारी स्वीकृत की।"),
    stale: L("Your details changed after you approved. Check them and approve again.", "मंजुरीनंतर तुमची माहिती बदलली. ती तपासून पुन्हा मंजूर करा.", "स्वीकृति के बाद आपकी जानकारी बदली। जाँचें और फिर से स्वीकृत करें।"),
    handoffIntro: L(
      "This app does not submit applications. You apply yourself on the official portal: you log in there and complete any OTP or CAPTCHA. We never ask for your portal password.",
      "हे अ‍ॅप अर्ज सादर करत नाही. तुम्ही अधिकृत पोर्टलवर स्वतः अर्ज करा: तिथे लॉगिन करा आणि OTP/कॅप्चा पूर्ण करा. आम्ही तुमचा पोर्टल पासवर्ड कधीच मागत नाही.",
      "यह ऐप आवेदन जमा नहीं करता। आप आधिकारिक पोर्टल पर स्वयं आवेदन करें: वहाँ लॉग इन करें और OTP/कैप्चा पूरा करें। हम आपका पोर्टल पासवर्ड कभी नहीं माँगते।",
    ),
    handoff: L("Open the official portal", "अधिकृत पोर्टल उघडा", "आधिकारिक पोर्टल खोलें"),
    handedOff: L("You opened the official portal on {{date}}.", "तुम्ही {{date}} रोजी अधिकृत पोर्टल उघडले.", "आपने {{date}} को आधिकारिक पोर्टल खोला।"),
    reference: L("Application ID shown by the portal", "पोर्टलने दिलेला अर्ज क्रमांक", "पोर्टल द्वारा दिया गया आवेदन क्रमांक"),
    referenceHelp: L("Type it exactly as the portal shows it. This app never creates reference numbers.", "पोर्टलवर दिसतो तसाच टाइप करा. हे अ‍ॅप कधीही क्रमांक तयार करत नाही.", "पोर्टल पर जैसा दिखे वैसा ही लिखें। यह ऐप कभी क्रमांक नहीं बनाता।"),
    saveReference: L("Save application ID", "अर्ज क्रमांक जतन करा", "आवेदन क्रमांक सहेजें"),
    localTitle: L("Progress in this app", "या अ‍ॅपमधील प्रगती", "इस ऐप में प्रगति"),
    govTitle: L("Status on the official portal (reported by you)", "अधिकृत पोर्टलवरील स्थिती (तुम्ही नोंदवलेली)", "आधिकारिक पोर्टल पर स्थिति (आपके द्वारा दर्ज)"),
    govHelp: L("We cannot read the portal. Update this when the portal shows a new status.", "आम्ही पोर्टल वाचू शकत नाही. पोर्टलवर नवीन स्थिती दिसल्यावर ही बदला.", "हम पोर्टल नहीं पढ़ सकते। पोर्टल पर नई स्थिति दिखे तब इसे बदलें।"),
    note: L("Note (optional)", "टीप (ऐच्छिक)", "टिप्पणी (वैकल्पिक)"),
    saveStatus: L("Save status", "स्थिती जतन करा", "स्थिति सहेजें"),
    lastUpdate: L("Updated {{date}}", "{{date}} रोजी बदलले", "{{date}} को अपडेट"),
    history: L("History", "इतिहास", "इतिहास"),
    stage: {
      not_started: L("Not started", "सुरू केलेले नाही", "शुरू नहीं"),
      preparing: L("Preparing", "तयारी सुरू", "तैयारी जारी"),
      approved: L("Approved by you", "तुम्ही मंजूर केले", "आपने स्वीकृत किया"),
      handed_off: L("Applying on the official portal", "अधिकृत पोर्टलवर अर्ज", "आधिकारिक पोर्टल पर आवेदन"),
    },
    govStatus: {
      not_reported: L("Not reported yet", "अजून नोंदवलेले नाही", "अभी दर्ज नहीं"),
      submitted: L("Submitted", "सादर केला", "जमा किया"),
      under_scrutiny: L("Under scrutiny", "छाननी सुरू", "जाँच जारी"),
      returned_for_correction: L("Sent back for correction", "दुरुस्तीसाठी परत", "सुधार के लिए लौटाया"),
      approved: L("Approved", "मंजूर", "स्वीकृत"),
      rejected: L("Rejected", "नाकारला", "अस्वीकृत"),
      disbursed: L("Amount paid", "रक्कम जमा", "राशि भुगतान"),
    },
    event: {
      started: L("Started preparing", "तयारी सुरू केली", "तैयारी शुरू की"),
      approved: L("Approved the details", "माहिती मंजूर केली", "जानकारी स्वीकृत की"),
      handed_off: L("Opened the official portal", "अधिकृत पोर्टल उघडले", "आधिकारिक पोर्टल खोला"),
      reference_entered: L("Saved the application ID", "अर्ज क्रमांक जतन केला", "आवेदन क्रमांक सहेजा"),
      government_status_reported: L("Reported the portal status", "पोर्टलची स्थिती नोंदवली", "पोर्टल की स्थिति दर्ज की"),
    },
  },
  applications: {
    eyebrow: L("Applications", "अर्ज", "आवेदन"),
    title: L("My applications", "माझे अर्ज", "मेरे आवेदन"),
    intro: L("Schemes you are preparing or have applied for.", "तुम्ही तयारी करत असलेल्या किंवा अर्ज केलेल्या योजना.", "जिन योजनाओं की आप तैयारी कर रहे हैं या आवेदन किया है।"),
    none: L("No application yet. Open a scheme and choose “Prepare application”.", "अजून अर्ज नाही. एखादी योजना उघडा आणि “अर्जाची तयारी करा” निवडा.", "अभी कोई आवेदन नहीं। कोई योजना खोलें और “आवेदन तैयार करें” चुनें।"),
    open: L("Open", "उघडा", "खोलें"),
    local: L("In this app", "या अ‍ॅपमध्ये", "इस ऐप में"),
    gov: L("On the portal (reported by you)", "पोर्टलवर (तुम्ही नोंदवलेले)", "पोर्टल पर (आपके द्वारा दर्ज)"),
  },
  schemesX: {
    level: {
      state: L("State scheme", "राज्य योजना", "राज्य योजना"),
      central: L("Central scheme", "केंद्र योजना", "केंद्रीय योजना"),
      centrally_sponsored: L("Centrally sponsored", "केंद्र पुरस्कृत", "केंद्र प्रायोजित"),
    },
    levelFilter: L("Scheme type", "योजनेचा प्रकार", "योजना का प्रकार"),
    allLevels: L("All types", "सर्व प्रकार", "सभी प्रकार"),
    educationFilter: L("Course level", "अभ्यासक्रम स्तर", "पाठ्यक्रम स्तर"),
    allEducation: L("All course levels", "सर्व स्तर", "सभी स्तर"),
    verified: L("Verified {{date}}", "{{date}} रोजी पडताळले", "{{date}} को सत्यापित"),
    grNotChecked: L(
      "Rules taken from the official scheme page; the GR PDF is not cross-checked yet.",
      "नियम अधिकृत योजना पानावरून घेतले; जीआर पीडीएफशी अजून ताडून पाहिलेले नाहीत.",
      "नियम आधिकारिक योजना पेज से लिए गए; जीआर पीडीएफ से अभी मिलान नहीं हुआ।",
    ),
    save: L("Save", "जतन करा", "सहेजें"),
    saved: L("Saved", "जतन केले", "सहेजा गया"),
    savedOnly: L("Saved only", "फक्त जतन केलेल्या", "केवल सहेजी गई"),
    savedHint: L("Saved on this device", "या उपकरणावर जतन", "इस डिवाइस पर सहेजा गया"),
    compare: L("Compare", "तुलना", "तुलना"),
    compareSelected: L("Compare ({{count}})", "तुलना ({{count}})", "तुलना ({{count}})"),
    compareTitle: L("Compare schemes", "योजनांची तुलना", "योजनाओं की तुलना"),
    compareClear: L("Clear", "काढा", "हटाएँ"),
    compareMax: L("You can compare up to 3 schemes.", "जास्तीत जास्त ३ योजनांची तुलना करता येते.", "अधिकतम 3 योजनाओं की तुलना कर सकते हैं।"),
    pendingTitle: L("On official portals, rules not verified yet ({{count}})", "अधिकृत पोर्टलवर, नियम अजून पडताळलेले नाहीत ({{count}})", "आधिकारिक पोर्टल पर, नियम अभी सत्यापित नहीं ({{count}})"),
    pendingIntro: L(
      "Listed so you know they exist. No eligibility result is shown until their rules are verified from an official source.",
      "त्या अस्तित्वात आहेत हे कळावे म्हणून दाखवल्या आहेत. नियम अधिकृत स्रोतातून पडताळेपर्यंत पात्रता निकाल दाखवला जात नाही.",
      "ये मौजूद हैं यह बताने के लिए दिखाई गई हैं। नियम आधिकारिक स्रोत से सत्यापित होने तक पात्रता परिणाम नहीं दिखाया जाता।",
    ),
    openOfficial: L("Official page", "अधिकृत पान", "आधिकारिक पेज"),
    verification: L("Source and verification", "स्रोत आणि पडताळणी", "स्रोत और सत्यापन"),
    lastVerified: L("Last verified", "शेवटची पडताळणी", "अंतिम सत्यापन"),
    sourceKind: {
      official_portal: L("Official scheme page", "अधिकृत योजना पान", "आधिकारिक योजना पेज"),
      gr: L("Government Resolution (GR)", "शासन निर्णय (जीआर)", "शासन निर्णय (जीआर)"),
      guidelines: L("Official guidelines", "अधिकृत मार्गदर्शक सूचना", "आधिकारिक दिशानिर्देश"),
      synthetic: L("Synthetic test data", "चाचणी माहिती", "परीक्षण डेटा"),
    },
    rulesVersion: L("Rule version", "नियम आवृत्ती", "नियम संस्करण"),
    alert: L(
      "The official source for this scheme changed on {{date}}. Our rules are being re-checked: confirm the details on the official page.",
      "या योजनेचा अधिकृत स्रोत {{date}} रोजी बदलला. आमचे नियम पुन्हा तपासले जात आहेत: अधिकृत पानावर माहिती खात्री करा.",
      "इस योजना का आधिकारिक स्रोत {{date}} को बदला। हमारे नियम फिर से जाँचे जा रहे हैं: आधिकारिक पेज पर पुष्टि करें।",
    ),
    department: L("Department", "विभाग", "विभाग"),
  },
  monitoring: {
    tab: L("Source monitoring", "स्रोत देखरेख", "स्रोत निगरानी"),
    intro: L(
      "The app watches the official scheme sources for new schemes and changes. MahaDBT, myScheme and DigiLocker are never fetched automatically: save the page or PDF and upload it here, and the same change detection runs. Nothing is published without review.",
      "नवीन योजना आणि बदलांसाठी अ‍ॅप अधिकृत स्रोतांवर लक्ष ठेवते. MahaDBT, myScheme आणि DigiLocker कधीही आपोआप उघडले जात नाहीत: पान किंवा पीडीएफ जतन करून येथे अपलोड करा. पुनरावलोकनाशिवाय काहीही प्रकाशित होत नाही.",
      "ऐप नई योजनाओं और बदलावों के लिए आधिकारिक स्रोतों पर नज़र रखता है। MahaDBT, myScheme और DigiLocker कभी स्वचालित रूप से नहीं खोले जाते: पेज या पीडीएफ सहेजकर यहाँ अपलोड करें। समीक्षा के बिना कुछ भी प्रकाशित नहीं होता।",
    ),
    lastScan: L("Last scan", "शेवटची तपासणी", "अंतिम जाँच"),
    never: L("Never", "कधीच नाही", "कभी नहीं"),
    sources: L("Sources monitored", "देखरेखीतील स्रोत", "निगरानी में स्रोत"),
    split: L("{{auto}} automatic · {{manual}} manual", "{{auto}} स्वयंचलित · {{manual}} हस्तचलित", "{{auto}} स्वचालित · {{manual}} मैनुअल"),
    newSchemes: L("New schemes detected", "नवीन योजना आढळल्या", "नई योजनाएँ मिलीं"),
    changed: L("Changed sources", "बदललेले स्रोत", "बदले स्रोत"),
    pendingExtraction: L("Waiting for extraction", "काढणी बाकी", "निष्कर्षण बाकी"),
    pendingValidation: L("Waiting for review", "पुनरावलोकन बाकी", "समीक्षा बाकी"),
    published: L("Updates published (30 days)", "प्रकाशित बदल (३० दिवस)", "प्रकाशित अपडेट (30 दिन)"),
    failed: L("Failed checks", "अयशस्वी तपासण्या", "विफल जाँच"),
    manualDue: L("Manual checks due", "हस्तचलित तपासणी बाकी", "मैनुअल जाँच बाकी"),
    coverage: L("Scheme inventory", "योजना यादी", "योजना सूची"),
    coverageStatus: {
      verified: L("Verified and published", "पडताळून प्रकाशित", "सत्यापित और प्रकाशित"),
      awaiting_source: L("Awaiting official source", "अधिकृत स्रोताची प्रतीक्षा", "आधिकारिक स्रोत की प्रतीक्षा"),
      incomplete: L("Incomplete", "अपूर्ण", "अपूर्ण"),
      out_of_scope: L("Out of scope", "कार्यक्षेत्राबाहेर", "दायरे से बाहर"),
    },
    scanNow: L("Scan now", "आता तपासा", "अभी जाँचें"),
    events: L("Open items", "प्रलंबित बाबी", "लंबित मामले"),
    noEvents: L("Nothing to act on.", "करण्यासारखे काही नाही.", "करने को कुछ नहीं।"),
    resolve: L("Mark handled", "हाताळले म्हणून नोंदवा", "निपटाया चिह्नित करें"),
    resolution: L("What did you do?", "तुम्ही काय केले?", "आपने क्या किया?"),
    upload: L("Upload saved copy", "जतन केलेली प्रत अपलोड करा", "सहेजी गई प्रति अपलोड करें"),
    sourcesTitle: L("Sources", "स्रोत", "स्रोत"),
    lastChecked: L("Last checked", "शेवटची तपासणी", "अंतिम जाँच"),
    reviewQueue: L("Sent to the review queue (job {{id}})", "पुनरावलोकन रांगेत पाठवले (काम {{id}})", "समीक्षा कतार में भेजा (कार्य {{id}})"),
    policy: {
      automatic: L("Automatic", "स्वयंचलित", "स्वचालित"),
      manual: L("Manual", "हस्तचलित", "मैनुअल"),
    },
    eventKind: {
      first_snapshot: L("First copy stored", "पहिली प्रत जतन", "पहली प्रति सहेजी"),
      changed: L("Content changed", "मजकूर बदलला", "सामग्री बदली"),
      new_item: L("New scheme listed", "नवीन योजना सूचीबद्ध", "नई योजना सूचीबद्ध"),
      removed_item: L("No longer listed", "यादीतून काढली", "सूची से हटाई गई"),
      error: L("Could not fetch", "मिळवता आले नाही", "प्राप्त नहीं हो सका"),
      manual_check_due: L("Manual check due", "हस्तचलित तपासणी बाकी", "मैनुअल जाँच बाकी"),
    },
  },
};

function pick(node, lang) {
  if (node && typeof node === "object" && "en" in node && "mr" in node && "hi" in node && typeof node.en === "string")
    return node[lang];
  return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, pick(v, lang)]));
}
function merge(target, add) {
  for (const [k, v] of Object.entries(add)) {
    if (typeof v === "object") {
      target[k] = target[k] && typeof target[k] === "object" ? target[k] : {};
      merge(target[k], v);
    } else if (!(k in target)) target[k] = v;
  }
}
for (const lang of ["en", "mr", "hi"]) {
  const path = new URL(`../src/i18n/${lang}.json`, import.meta.url);
  const data = JSON.parse(fs.readFileSync(path, "utf8"));
  const add = pick(tree, lang);
  // admin tab label lives under admin.tabs
  add.admin = { tabs: { monitoring: add.monitoring.tab } };
  merge(data, add);
  fs.writeFileSync(path, JSON.stringify(data, null, 2) + "\n", "utf8");
}
console.log("merged");
