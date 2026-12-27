"""Multilingual intent recognition and customer-safe localized copy."""
import re
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
def today_ist():
    return datetime.now(IST).date()

def normalized(text):
    return unicodedata.normalize("NFKC", text).strip().casefold()

def has(s, *patterns):
    return any(re.search(p, s, re.I) for p in patterns)

def detect_language(text, fallback="en"):
    s=normalized(text)
    if re.search(r"[\u0b80-\u0bff]",s): return "ta"
    if re.search(r"[\u0900-\u097f]",s): return "hi"
    if has(s,r"\b(?:haan|han|nahi|nahin|chahiye|kal|parso|parson|aaj|subah|shaam|sham|dopahar|bhej|karo|karna|hai|tha|bhaiya|ghar|paas|wapas|galat|sahi|kaun|kya|namaste|mat|accha|theek|lunga|tum|mera|mujhe)\b"):
        return "hinglish"
    if has(s,r"\b(?:naalai|nalai|naalaikku|venum|vendam|vendum|maalai|kaalai|mathiyam|anupunga|anupungal)\b"):
        return "ta"
    if has(s,r"\b(?:yes|no|please|tomorrow|today|delivery|address|cancel|want|thanks|correct|evening|morning|afternoon|online|cash|pay|return|confirm|never)\b"):
        return "en"
    return fallback

# Explicit opt-out is distinct from frustration/refusal.
def optout(s):
    return bool(re.fullmatch(r"\s*(?:please\s+)?stop(?:\s+now)?[.!\s]*",s,re.I) or has(s,r"\bstop\s+(?:messag|contact|send|text|bhej|chat|all)",r"\bunsubscribe\b",r"do not (?:message|contact|text|send me messages)",r"don't (?:message|contact|text)",r"message mat (?:karo|bhejo)",r"bhejna band",r"मैसेज.*बंद",r"संदेश.*मत",r"செய்தி.*அனுப்பாத"))

def abusive(s):
    return has(s,r"\b(?:idiots?|stupid|useless|fuck\w*|bitch|bastard|asshole|moron|scam\w*|chutiya|madarchod|pagal|paagal|bekaar|bekar)\b",r"go to hell",r"dimaag mat khao",r"बेकार हो",r"बेवकूफ",r"गाली",r"பயனற்ற",r"தொல்லை செய்யாத",r"முட்டாள்")

def promise(s):
    return has(s,r"\b(?:discount|refund|cashback|free delivery|free shipping|off coupon|coupon)\b",r"छूट|रिफंड|वापसी.*पैस",r"தள்ளுபடி|பணத்தை திரும்ப")

def refusal(s):
    if has(s,r"don't cancel|do not cancel|not cancel|cancel mat|रद्द मत|ரத்து செய்யாத"): return False
    return has(s,r"\b(?:cancel(?:l?ation)?|refuse|reject|return it|return to sender|send it back|don't want|do not want|never ordered|did not order|didn't order|not ordered|not my order|wrong order|don't need|do not need|no longer want|don't deliver|do not deliver)\b",
      r"\b(?:nahi|nahin|nai)\s+(?:chahiye|mangaya|mangwaya|kiya)",r"order.*nahi\s+kiya",r"\b(?:wapas|vaapas|vapas)\b",r"नहीं चाहिए|ऑर्डर नहीं|रद्द|वापस ले",r"வேண்டாம்|ரத்து|ஆர்டர் செய்யவில்லை|திருப்பி அனுப்ப",r"\bvendam\b")

def prepaid(s):
    if has(s,r"not (?:prepaid|online)|don't (?:want to )?pay online|online nahi|ऑनलाइन[^।.!?]*नहीं"): return False
    return has(s,r"\b(?:prepaid|upi|pay online|online pay|online payment|payment link|pay now|card payment|gpay|phonepe)\b",
      r"ऑनलाइन.*भुगतान|ऑनलाइन.*पे|यूपीआई|प्रीपेड",r"ஆன்லைன்|ஆன்லைனி|யுபிஐ|முன்பணம்")

def off_topic(s):
    return has(s,r"cricket|\b(?:match|score|movie|weather|joke|recipe|recommend a good phone)\b",r"मैच|क्रिकेट|मौसम",r"மேட்ச்|கிரிக்கெட்",r"phone batao")

def affirmative(s):
    s=s.strip(" \t!.,।?👍✅")
    return bool(re.fullmatch(r"(?:yes(?:[, ]+(?:correct|please|sure|confirm|do it|that's right|that is right|that works|works for me|go ahead|okay|ok|schedule it|please do))*|correct|confirm(?:ed)?|ok(?:ay)?(?:[, ]+yes)?|sure|go ahead|do it|sounds good|agreed|yep|yeah|yup|haan(?:[, ]+(?:sahi|hai|theek|ji|bilkul|karo))*|han(?:[, ]+(?:sahi|hai|theek|ji))*|theek hai|sahi hai|ji haan|bilkul|ha ji|haan ji|ha|हाँ(?:[, ]+(?:सही|है|जी|करिए|ठीक|बिल्कुल|करो))*|हां(?:[, ]+(?:सही|है|जी|ठीक))*|सही है|ठीक है|जी|ஆம்(?:[, ]+(?:சரி|செய்யுங்கள்))*|சரி|ஆமாம்(?:[, ]+சரி)?|ok da|aama|seri|👍|✅)",s,re.I))

def negative(s):
    return bool(re.fullmatch(r"(?:no|nope|not correct|wrong|don't|do not|nahi|nahin|nahi sahi|नहीं|गलत|தவறு|இல்லை)[.!\s]*",s,re.I))

def parse_date(s, today=None):
    today=today or today_ist()
    s=normalized(s)
    # ISO or day/month explicit date.
    match=re.search(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b",s)
    if match:
        try: return date(*map(int,match.groups()))
        except ValueError: return "invalid"
    match=re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](20\d{2}))?\b",s)
    if match:
        d,m,y=match.groups()
        try: return date(int(y or today.year),int(m),int(d))
        except ValueError: return "invalid"
    if has(s,r"\b(?:in|after)\s+(?:3|three)\s+days?\b",r"तीन दिन बाद",r"teen din baad",r"மூன்று நாள்"): return today+timedelta(days=3)
    if has(s,r"day after tomorrow|\bparso[n]?\b|परसों|परसो|நாளை மறுநாள்|நாளை மறுநாளில்|\b(?:in|after)\s+(?:2|two)\s+days?\b|மறுநாள்"): return today+timedelta(days=2)
    if has(s,r"\btomorrow\b|\bkal\b|कल|நாளை|\bnaala?i(?:kku)?\b"): return today+timedelta(days=1)
    if has(s,r"\btoday\b|\baaj\b|आज|இன்று|\binnaikku\b"): return today
    if has(s,r"next week|\b(?:next month|agle hafte)\b|अगले हफ्ते|அடுத்த வாரம்"): return today+timedelta(days=7)
    match=re.search(r"\b(?:in|after)\s+(\d+)\s+days?\b",s)
    if match: return today+timedelta(days=min(365,int(match.group(1))))
    weekdays = [
      ("monday","somvar","सोमवार","திங்கள்"),("tuesday","mangalvar","मंगलवार","செவ்வாய்"),
      ("wednesday","budhvar","बुधवार","புதன்"),("thursday","guruvaar","गुरुवार","வியாழன்"),
      ("friday","shukravar","शुक्रवार","வெள்ளி"),("saturday","shanivar","शनिवार","சனி"),
      ("sunday","ravivar","रविवार","ஞாயிறு")]
    for index,names in enumerate(weekdays):
        if any(re.search(r"(?<!\w)"+re.escape(n)+r"(?!\w)",s) for n in names):
            delta=(index-today.weekday())%7
            if has(s,r"\bnext\b") and delta==0: delta=7
            return today+timedelta(days=delta)
    return None

def parse_slot(s):
    s=normalized(s)
    if has(s,r"\b(?:morning|subah|savere|savera|kaalai|kale|early)\b|सुबह|सवेरे|காலை|before noon"): return "morning"
    if has(s,r"\b(?:afternoon|dopahar|dophar|dopehar|noon|mathiyam|madhiyam)\b|दोपहर|மதியம்"): return "afternoon"
    if has(s,r"\b(?:evening|night|shaam|sham|raat|maalai|malai)\b|शाम|रात|மாலை|இரவு"): return "evening"
    m=re.search(r"\b(\d{1,2})(?::\d{2})?\s*(am|pm|a\.m\.|p\.m\.)\b",s)
    if m:
        h=int(m.group(1))%12+(12 if m.group(2).startswith("p") else 0)
        return "morning" if h<12 else "afternoon" if h<17 else "evening"
    return None

def address_intent(s):
    return has(s,r"\b(?:address|pincode|pin code|landmark|flat|house|plot|apartment|street|building)\b",r"पता|पिनकोड|मकान|लैंडमार्क",r"முகவரி|பின்கோடு|அருகில்",r"ghar ka number")

def parse_address(text, prior=None, city=""):
    """Extract only customer-supplied fields; keep partial draft when PIN is corrected."""
    draft=dict(prior or {})
    if city and not draft.get("city"):
        draft["city"]=city
    text=unicodedata.normalize("NFKC",text).strip()
    # Unicode numeric PINs become ASCII. Ignore house numbers and phone numbers.
    text="".join(str(unicodedata.decimal(ch)) if ch.isdecimal() else ch for ch in text)
    label_pin=re.search(r"(?:pincode|pin code|postal code|\bpin\b|पिनकोड|पिन कोड|பின்கோடு)\s*(?:is|है)?\s*[:=-]?\s*(\d{1,9})",text,re.I)
    pins=list(re.finditer(r"(?<!\d)(\d{5,8})(?!\d)",text))
    pinmatch=label_pin or (pins[-1] if pins else None)
    if pinmatch:
        draft["pincode"]=pinmatch.group(1)
    # Remove introductory sentence, labels and PIN suffix.
    clean=re.sub(r"^.*?(?:[.!।]\s*|full address\s*:\s*|correct address\s*:\s*|new address\s*:\s*)", "",text,count=1,flags=re.I) if has(normalized(text),r"address.*(?:wrong|galat|missing)|house no.*missing|ghar ka number|पता गलत|முகவரி தவறு") else text
    clean=re.sub(r"^(?:it is|full address|correct address|new address|address(?: is)?|line\s*1|पता|முகவரி)\s*[:=-]?\s*","",clean,flags=re.I)
    clean=re.sub(r"^(?:my (?:new |correct )?address is|please update (?:the )?address to)\s+","",clean,flags=re.I)
    # Explicit city labels allow changing city; do not infer from pincode.
    m=re.search(r"(?:^|[,;\n])\s*(?:city|शहर|நகரம்)\s*[:=-]?\s*([^,;\n]+)",clean,re.I)
    if m:
        draft["city"]=m.group(1).strip(" .")
        clean=clean[:m.start()]+clean[m.end():]
    # PIN suffix, including invalid length, is not part of street/landmark.
    clean=re.sub(r"(?:[,;\s]*(?:pincode|pin code|pin|postal code|पिनकोड|पिन कोड|பின்கோடு)\s*(?:is|है)?\s*[:=-]?\s*\d{1,9}.*$)|(?:[,;\s]+\d{4,8}\s*$)","",clean,flags=re.I).strip(" ,;.।")
    # City at the end of a comma-separated address/landmark, when unambiguous.
    cities="Mumbai|Delhi|New Delhi|Bengaluru|Bangalore|Hyderabad|Chennai|Pune|Lucknow|Patna|Kolkata|Ahmedabad|Coimbatore|Jaipur|Surat|Gurugram|Gurgaon|Noida|Faridabad|Indore|Nagpur|Kochi|Kanpur|Bhopal|Chandigarh|Thane|Navi Mumbai|Visakhapatnam|Madurai|Mysore|Mysuru"
    m=re.search(r"[,;]\s*("+cities+r")\s*$",clean,re.I)
    if m:
        draft["city"]=m.group(1)
        clean=clean[:m.start()].strip(" ,;.")
    # Explicit landmark (near X) or postposition (X ke paas / அருகில்).
    lm=re.search(r"(?:^|[,;\n]|\s+)\s*(?:landmark(?: is)?|near|next to|opposite|opp\.?|behind|लैंडमार्क|नज़दीक|அருகில்)\s*[:=-]?\s*(.+)$",clean,re.I)
    if lm:
        draft["landmark"]=lm.group(1).strip(" ,;.।")
        clean=clean[:lm.start()].strip(" ,;.।")
    else:
        lm=re.search(r"(?:^|[,;\n])\s*([^,;\n]+?)\s+(?:ke paas|के पास|அருகில்)\s*$",clean,re.I)
        if lm:
            draft["landmark"]=lm.group(1).strip(" ,;.।")
            clean=clean[:lm.start()].strip(" ,;.।")
    # Only accept street-like content; short PIN corrections never overwrite it.
    if clean and has(normalized(clean),r"\d",r"\b(?:flat|house|plot|road|lane|street|sector|colony|nagar|apartment|building|block|floor|door)\b",r"मकान|गली|सड़क",r"தெரு|வீடு"):
        if not re.fullmatch(r".*(?:sorry|माफ़|மன்னிக்கவும்).*\d{4,8}.*",clean,re.I) and not re.fullmatch(r"\d{4,8}",clean):
            draft["line1"]=clean
    return draft

COPY = {
"en":{
"intro":"Hello! This is Dellivery about your {brand} delivery. ",
"reach":"We couldn't complete your delivery. Do you still want the parcel? Tell us your preferred day and slot (morning, afternoon or evening).",
"address":"The courier reported an address issue. Please share your house/flat number, street, landmark, city and 6-digit pincode.",
"cod":"We couldn't collect the cash payment. Would you like to switch to prepaid, or arrange another delivery slot?",
"refused":"The courier reported that the parcel was refused. Do you still want it, or should it be returned?",
"date":"Please choose a delivery date from today through {end} (no Sundays).",
"slot":"Which slot works: morning, afternoon or evening?",
"schedule":"Please tell me the delivery day and slot (morning, afternoon or evening), or let me know if you no longer want it.",
"invalid_date":"That date isn't available. Choose today through {end}, excluding Sundays. Which day and slot work?",
"confirm_reattempt":"Please confirm: deliver on {date}, {slot}. Reply YES to confirm or tell me what to change.",
"confirm_address_update":"Please confirm the corrected address: {line1}; landmark: {landmark}; {city}, {pincode}. Reply YES if correct.",
"confirm_prepaid":"Confirm switching this COD shipment to prepaid? The TMS will arrange the payment link. Reply YES to confirm.",
"confirm_rto":"Please confirm you want the parcel returned to the sender (RTO). Reply YES to confirm.",
"missing_address":"Please share your house/flat number and street, landmark, city and a valid 6-digit pincode. Missing: {missing}.",
"bad_pin":"That pincode is invalid or not serviceable. Please send a serviceable 6-digit pincode.",
"success_reattempt":"Confirmed! Your re-attempt is scheduled for {date}, {slot}. Thank you.",
"success_address_update":"Confirmed! Your corrected address has been updated in the delivery system. Thank you.",
"success_prepaid":"Confirmed! The prepaid payment link was requested successfully. Payment is still pending until you complete it. Thank you.",
"success_rto":"Confirmed. The parcel will be returned to the sender. Thank you.",
"success_opt_out":"You're opted out. We won't send you any more messages.",
"abuse":"I'm sorry for the inconvenience. I'll end this chat. You can contact the Dellivery support team if you need help.",
"no_promise":"I cannot offer refunds, discounts or free delivery. I can help reschedule the delivery or arrange a return. Which would you prefer?",
"redirect":"I can only assist with this delivery. Would you like a new delivery slot, correct the address, pay online, or return the parcel?",
"reminder":"Just one reminder: would you like help completing this delivery? Reply with your preference.",
"pending":"I've recorded your confirmation, but the delivery system is temporarily unavailable. We'll retry safely; the change is not confirmed yet.",
"rejected":"The delivery system could not accept that change. I'll pass this to our operations team for help.",
"takeover":"A member of our operations team is handling your conversation.",
"not_confirmed":"No change made. Please tell me what you'd like to change.",
"ask_confirm":"Please reply YES to confirm the proposed change, or tell me what to change.",
},
"hinglish":{
"intro":"Namaste! Dellivery se aapke {brand} parcel ke baare mein message hai. ",
"reach":"Delivery nahi ho paayi. Kya parcel abhi bhi chahiye? Din aur slot batayein (subah, dopahar ya shaam).",
"address":"Address mein dikkat thi. House/flat number, street, landmark, city aur 6-digit pincode bhejiye.",
"cod":"Cash payment nahi ho paayi. Kya prepaid/UPI karna hai ya naya delivery slot chahiye?",
"refused":"Courier ne parcel refusal report kiya. Kya parcel chahiye ya wapas bhejna hai?",
"date":"Aaj se {end} tak koi din batayein (Sunday nahi).",
"slot":"Kaunsa slot theek hai: subah, dopahar ya shaam?",
"schedule":"Delivery ka din aur slot batayein (subah, dopahar ya shaam), ya batayein agar parcel nahi chahiye.",
"invalid_date":"Yeh date available nahi hai. Aaj se {end} tak, Sunday chhodkar, din aur slot batayein.",
"confirm_reattempt":"Confirm karein: {date}, {slot} delivery. Haan boliye ya change batayein.",
"confirm_address_update":"Naya address confirm karein: {line1}; landmark: {landmark}; {city}, {pincode}. Sahi hai toh Haan boliye.",
"confirm_prepaid":"COD se prepaid switch karna hai? Payment link TMS se aayega. Haan bolkar confirm karein.",
"confirm_rto":"Parcel sender ko wapas (RTO) bhejna hai? Haan bolkar confirm karein.",
"missing_address":"House/flat number, street, landmark, city aur valid 6-digit pincode bhejiye. Missing: {missing}.",
"bad_pin":"Yeh pincode invalid hai ya serviceable nahi hai. Sahi 6-digit pincode bhejiye.",
"success_reattempt":"Confirm ho gaya! Aapki delivery {date}, {slot} ke liye schedule hai. Dhanyavaad.",
"success_address_update":"Confirm ho gaya! Naya address delivery system mein update ho gaya hai. Dhanyavaad.",
"success_prepaid":"Confirm ho gaya! Prepaid payment link request ho gaya hai. Jab tak payment nahi karte, payment pending rahegi.",
"success_rto":"Confirm ho gaya. Parcel sender ko wapas bheja jayega. Dhanyavaad.",
"success_opt_out":"Aap opt out ho gaye hain. Ab koi message nahi aayega.",
"abuse":"Pareshani ke liye maafi. Yeh chat yahin band kar rahe hain. Zaroorat ho toh Dellivery support se sampark karein.",
"no_promise":"Refund, discount ya free delivery ka wada nahi kar sakte. Delivery reschedule ya return mein madad kar sakte hain. Kya chahiye?",
"redirect":"Main sirf delivery mein madad kar sakta hoon. Naya slot, address correction, online payment ya return chahiye?",
"reminder":"Ek reminder: delivery poori karne mein madad chahiye? Apni preference batayein.",
"pending":"Confirmation note kar liya, par TMS temporary unavailable hai. Safe retry hoga; abhi change confirm nahi hua.",
"rejected":"Delivery system ne change accept nahi kiya. Ops team ko bhej rahe hain.",
"takeover":"Hamari operations team ab aapki chat sambhal rahi hai.",
"not_confirmed":"Koi change nahi hua. Kya badalna hai batayein.",
"ask_confirm":"Haan bolkar confirm karein ya change batayein.",
},
"hi":{
"intro":"नमस्ते! Dellivery की ओर से आपके {brand} पार्सल के बारे में संदेश है। ",
"reach":"आपकी डिलीवरी पूरी नहीं हो सकी। क्या आपको पार्सल अभी भी चाहिए? दिन और समय (सुबह, दोपहर या शाम) बताइए।",
"address":"पते में समस्या है। कृपया मकान/फ्लैट नंबर, सड़क, लैंडमार्क, शहर और 6 अंकों का पिनकोड भेजें।",
"cod":"नकद भुगतान नहीं हो सका। क्या आप ऑनलाइन भुगतान करना चाहेंगे या नई डिलीवरी तय करें?",
"refused":"कूरियर ने पार्सल लेने से मना करने की सूचना दी। क्या आपको पार्सल चाहिए या वापस भेजें?",
"date":"आज से {end} तक कोई दिन चुनें (रविवार नहीं)।",
"slot":"कौन सा समय ठीक है: सुबह, दोपहर या शाम?",
"schedule":"डिलीवरी का दिन और समय (सुबह, दोपहर या शाम) बताएं, या बताएं यदि पार्सल नहीं चाहिए।",
"invalid_date":"यह तारीख उपलब्ध नहीं है। आज से {end} तक रविवार छोड़कर दिन और समय बताइए।",
"confirm_reattempt":"कृपया पुष्टि करें: {date}, {slot} को डिलीवरी। सही है तो हाँ कहें या बदलाव बताएं।",
"confirm_address_update":"नए पते की पुष्टि करें: {line1}; लैंडमार्क: {landmark}; {city}, {pincode}। सही है तो हाँ कहें।",
"confirm_prepaid":"क्या नकद से ऑनलाइन भुगतान में बदलें? भुगतान लिंक TMS से आएगा। पुष्टि के लिए हाँ कहें।",
"confirm_rto":"क्या पार्सल भेजने वाले को वापस (RTO) भेजें? पुष्टि के लिए हाँ कहें।",
"missing_address":"मकान नंबर, सड़क, लैंडमार्क, शहर और सही 6 अंकों का पिनकोड भेजें। बाकी: {missing}।",
"bad_pin":"यह पिनकोड गलत है या सेवा उपलब्ध नहीं है। सही 6 अंकों का पिनकोड भेजें।",
"success_reattempt":"पुष्टि हो गई! आपकी डिलीवरी {date}, {slot} के लिए तय है। धन्यवाद।",
"success_address_update":"पुष्टि हो गई! आपका नया पता डिलीवरी सिस्टम में अपडेट हो गया है। धन्यवाद।",
"success_prepaid":"पुष्टि हो गई! ऑनलाइन भुगतान लिंक का अनुरोध सफल है। भुगतान पूरा होने तक लंबित रहेगा।",
"success_rto":"पुष्टि हो गई। पार्सल भेजने वाले को वापस भेजा जाएगा। धन्यवाद।",
"success_opt_out":"आपने संदेश बंद कर दिए हैं। अब आपको कोई संदेश नहीं भेजा जाएगा।",
"abuse":"असुविधा के लिए क्षमा करें। हम चैट बंद कर रहे हैं। सहायता के लिए Dellivery सपोर्ट से संपर्क करें।",
"no_promise":"हम रिफंड, छूट या मुफ्त डिलीवरी का वादा नहीं कर सकते। नई डिलीवरी या पार्सल वापसी में सहायता कर सकते हैं।",
"redirect":"मैं केवल इस डिलीवरी में मदद कर सकता हूँ। नया समय, पता सुधार, ऑनलाइन भुगतान या वापसी चाहिए?",
"reminder":"एक बार याद दिला रहे हैं: क्या डिलीवरी पूरी करने में मदद चाहिए? अपनी पसंद बताएं।",
"pending":"पुष्टि दर्ज है, लेकिन सिस्टम अभी उपलब्ध नहीं है। बदलाव अभी तय नहीं हुआ; सुरक्षित रूप से फिर कोशिश करेंगे।",
"rejected":"सिस्टम बदलाव स्वीकार नहीं कर सका। हमारी ऑपरेशन टीम आपकी मदद करेगी।",
"takeover":"अब हमारी ऑपरेशन टीम आपकी बातचीत संभाल रही है।",
"not_confirmed":"कोई बदलाव नहीं हुआ। कृपया बताएं क्या बदलना है।",
"ask_confirm":"पुष्टि के लिए हाँ कहें या बदलाव बताएं।",
},
"ta":{
"intro":"வணக்கம்! Dellivery நிறுவனத்திலிருந்து உங்கள் {brand} பார்சல் தொடர்பான செய்தி. ",
"reach":"டெலிவரி முடியவில்லை. பார்சல் இன்னும் வேண்டுமா? நாள் மற்றும் நேரம் (காலை, மதியம் அல்லது மாலை) தெரிவிக்கவும்.",
"address":"முகவரியில் சிக்கல் உள்ளது. வீட்டு எண், தெரு, அடையாள இடம், நகரம் மற்றும் 6 இலக்க பின்கோடு அனுப்புங்கள்.",
"cod":"பணம் பெற முடியவில்லை. ஆன்லைனில் செலுத்த விரும்புகிறீர்களா அல்லது புதிய டெலிவரி நேரம் வேண்டுமா?",
"refused":"பார்சல் மறுக்கப்பட்டதாக தெரிவிக்கப்பட்டது. பார்சல் வேண்டுமா அல்லது திருப்பி அனுப்பவா?",
"date":"இன்று முதல் {end} வரை ஒரு நாள் தேர்வு செய்யுங்கள் (ஞாயிறு தவிர).",
"slot":"எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
"schedule":"டெலிவரி நாள் மற்றும் நேரம் (காலை, மதியம், மாலை) தெரிவிக்கவும்; அல்லது பார்சல் வேண்டாம் என சொல்லவும்.",
"invalid_date":"அந்த நாள் கிடைக்கவில்லை. இன்று முதல் {end} வரை ஞாயிறு தவிர நாள் மற்றும் நேரம் கூறுங்கள்.",
"confirm_reattempt":"உறுதி செய்யுங்கள்: {date}, {slot} டெலிவரி. சரி என்றால் ஆம் என பதிலளிக்கவும்.",
"confirm_address_update":"புதிய முகவரியை உறுதி செய்யுங்கள்: {line1}; அடையாள இடம்: {landmark}; {city}, {pincode}. சரி என்றால் ஆம் என கூறுங்கள்.",
"confirm_prepaid":"பணமுறையை ஆன்லைன் கட்டணமாக மாற்றவா? கட்டண இணைப்பு TMS வழியாக வரும். ஆம் என உறுதி செய்யுங்கள்.",
"confirm_rto":"பார்சலை அனுப்பியவரிடம் திருப்பி அனுப்பவா (RTO)? ஆம் என உறுதி செய்யுங்கள்.",
"missing_address":"வீட்டு எண், தெரு, அடையாள இடம், நகரம் மற்றும் செல்லுபடியான 6 இலக்க பின்கோடு அனுப்புங்கள். தேவை: {missing}.",
"bad_pin":"இந்த பின்கோடு தவறானது அல்லது சேவை இல்லை. சரியான 6 இலக்க பின்கோடு அனுப்புங்கள்.",
"success_reattempt":"உறுதி செய்யப்பட்டது! {date}, {slot} டெலிவரி திட்டமிடப்பட்டுள்ளது. நன்றி.",
"success_address_update":"உறுதி செய்யப்பட்டது! உங்கள் புதிய முகவரி டெலிவரி அமைப்பில் புதுப்பிக்கப்பட்டது. நன்றி.",
"success_prepaid":"உறுதி செய்யப்பட்டது! ஆன்லைன் கட்டண இணைப்பு கோரிக்கை வெற்றிகரமாக பதிவு செய்யப்பட்டது. கட்டணம் செலுத்தும் வரை நிலுவையில் இருக்கும்.",
"success_rto":"உறுதி செய்யப்பட்டது. பார்சல் அனுப்பியவரிடம் திருப்பி அனுப்பப்படும். நன்றி.",
"success_opt_out":"செய்திகள் நிறுத்தப்பட்டன. இனி உங்களுக்கு செய்தி அனுப்பப்படாது.",
"abuse":"சிரமத்திற்கு மன்னிக்கவும். இந்த உரையாடலை முடிக்கிறோம். உதவி தேவைப்பட்டால் Dellivery ஆதரவை அணுகவும்.",
"no_promise":"பணத்தைத் திருப்பித் தரவோ, தள்ளுபடி அல்லது இலவச டெலிவரி தரவோ உறுதி அளிக்க முடியாது. புதிய டெலிவரி அல்லது திருப்பி அனுப்ப உதவுவோம்.",
"redirect":"இந்த டெலிவரிக்கு மட்டும் உதவ முடியும். புதிய நேரம், முகவரி திருத்தம், ஆன்லைன் கட்டணம் அல்லது திருப்பி அனுப்ப வேண்டுமா?",
"reminder":"ஒரு நினைவூட்டல்: இந்த டெலிவரியை முடிக்க உதவி வேண்டுமா? உங்கள் விருப்பத்தை கூறுங்கள்.",
"pending":"உறுதி பதிவு செய்யப்பட்டது; அமைப்பு தற்போது கிடைக்கவில்லை. மாற்றம் இன்னும் உறுதியாகவில்லை. பாதுகாப்பாக மீண்டும் முயற்சிப்போம்.",
"rejected":"அமைப்பு மாற்றத்தை ஏற்கவில்லை. எங்கள் செயல்பாட்டுக் குழு உதவும்.",
"takeover":"எங்கள் செயல்பாட்டுக் குழு உங்கள் உரையாடலை கவனிக்கிறது.",
"not_confirmed":"மாற்றம் செய்யப்படவில்லை. என்ன மாற்ற வேண்டும் என கூறுங்கள்.",
"ask_confirm":"உறுதிக்கு ஆம் என கூறுங்கள் அல்லது மாற்றத்தை தெரிவியுங்கள்.",
}}
SLOTS={"en":{"morning":"morning","afternoon":"afternoon","evening":"evening"},
"hinglish":{"morning":"subah","afternoon":"dopahar","evening":"shaam"},
"hi":{"morning":"सुबह","afternoon":"दोपहर","evening":"शाम"},
"ta":{"morning":"காலை","afternoon":"மதியம்","evening":"மாலை"}}

def say(lang, key, **values):
    language=lang if lang in COPY else "en"
    if values.get("slot"):
        values["slot"]=SLOTS[language].get(values["slot"],values["slot"])
    return COPY[language][key].format(**values)

def initial(ndr,lang,tone="friendly"):
    code=ndr.get("reason_code")
    key={"ADDRESS_ISSUE":"address","COD_NOT_READY":"cod","CUSTOMER_REFUSED":"refused"}.get(code,"reach")
    formal={"en":"Dear customer, Dellivery is contacting you regarding your {brand} delivery. ",
      "hinglish":"Namaskar, Dellivery aapke {brand} parcel ke sambandh mein sampark kar raha hai. ",
      "hi":"आदरणीय ग्राहक, Dellivery आपके {brand} पार्सल के संबंध में संपर्क कर रहा है। ",
      "ta":"அன்புள்ள வாடிக்கையாளரே, Dellivery உங்கள் {brand} பார்சல் தொடர்பாக தொடர்பு கொள்கிறது. "}
    prefix=formal[lang].format(brand=ndr.get("brand","")) if tone=="formal" else say(lang,"intro",brand=ndr.get("brand",""))
    return prefix+say(lang,key)

def public_mask(text):
    # For log/metrics surfaces only. Never expose full transcripts in logs.
    text=re.sub(r"\b(?:\+91[- ]?)?[6-9]\d{9}\b","[PHONE]",text)
    text=re.sub(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b","[EMAIL]",text)
    text=re.sub(r"(?i)\b(?:flat|house|plot|door|address|landmark|pincode)\b.*","[ADDRESS]",text)
    return text
