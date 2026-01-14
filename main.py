import streamlit as st
import google.generativeai as genai
import firebase_admin
from firebase_admin import credentials, firestore
import yfinance as yf
import json
import pandas as pd
from datetime import datetime
import pytz

# --- 1. CONFIGURATION & STYLE ---
st.set_page_config(page_title="Elliott Wave AI Pro", page_icon="🌊", layout="wide")

st.markdown("""
    <style>
    .stButton>button {
        width: 100%;
        background-color: #0E1117;
        color: #00FF00;
        border: 1px solid #00FF00;
        border-radius: 10px;
    }
    .stButton>button:hover {
        background-color: #00FF00;
        color: black;
    }
    </style>
""", unsafe_allow_html=True)

# --- 2. SECURE CONNECTION SETUP ---

if "GEMINI_API_KEY" in st.secrets:
    genai.configure(api_key=st.secrets["GEMINI_API_KEY"])

if not firebase_admin._apps:
    try:
        if "firebase_json" in st.secrets:
            cred_info = json.loads(st.secrets["firebase_json"])
            cred = credentials.Certificate(cred_info)
            firebase_admin.initialize_app(cred)
    except Exception as e:
        st.error(f"❌ Connection Error: {e}")

try:
    db = firestore.client()
except:
    db = None

# --- 3. HELPER FUNCTIONS ---

def get_sl_time():
    tz = pytz.timezone('Asia/Colombo')
    return datetime.now(tz).strftime("%Y-%m-%d")

def check_login(email, password):
    if not db: return False, "Database not connected", None
    try:
        docs = db.collection("user").where("email", "==", email).stream()
        for doc in docs:
            data = doc.to_dict()
            if data.get("password") == password:
                return True, data, doc.id
            else:
                return False, "Invalid Password", None
        return False, "User not found", None
    except Exception as e:
        return False, str(e), None

def check_limits(doc_id):
    if not db: return False, 0
    today = get_sl_time()
    try:
        ref = db.collection("user").document(doc_id)
        doc = ref.get()
        if doc.exists:
            data = doc.to_dict()
            last_date = data.get("last_usage_date", "")
            count = data.get("daily_count", 0)
            if last_date != today:
                ref.update({"last_usage_date": today, "daily_count": 0})
                return True, 0
            elif count < 5:
                return True, count
            else:
                return False, count
    except:
        pass
    return False, 0

def update_usage(doc_id):
    if db and doc_id:
        db.collection("user").document(doc_id).update({
            "daily_count": firestore.Increment(1),
            "last_usage_date": get_sl_time()
        })

@st.cache_data
def get_forex_data(ticker, timeframe):
    tf_map = {"15m":"15m", "30m":"30m", "1h":"1h", "4h":"1h", "1d":"1d"}
    period = "5d" if timeframe in ["15m", "30m", "1h", "4h"] else "1mo"
    try:
        df = yf.download(ticker, period=period, interval=tf_map.get(timeframe, "1d"), progress=False)
        return df.tail(20).to_string() if not df.empty else "No Data"
    except:
        return "Error Fetching Data"

def get_theory():
    if not db: return "N/A", "N/A"
    try:
        t = db.collection("ElliottTheory").document("PDF_Data").get().to_dict()
        r = db.collection("ElliottTheory").document("Technical_Rules").get().to_dict()
        return t, r
    except:
        return "N/A", "N/A"

# --- 4. UI LOGIC ---

# Session State Initialization
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_email = ""
    st.session_state.user_doc_id = ""

# Analysis Result එක Save කරගන්න අලුත් State variable එකක්
if "analysis_result" not in st.session_state:
    st.session_state.analysis_result = None
if "analyzed_pair" not in st.session_state:
    st.session_state.analyzed_pair = ""

# --- LOGIN SCREEN ---
if not st.session_state.logged_in:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h1 style='text-align: center;'>🌊 Forex AI Login</h1>", unsafe_allow_html=True)
        st.markdown("---")
        
        email = st.text_input("📧 Email Address")
        password = st.text_input("🔑 Password", type="password")
        
        if st.button("🚀 Access System"):
            success, msg, doc_id = check_login(email, password)
            if success:
                st.session_state.logged_in = True
                st.session_state.user_email = email
                st.session_state.user_doc_id = doc_id
                st.rerun()
            else:
                st.error(f"Login Failed: {msg}")

# --- MAIN DASHBOARD ---
else:
    with st.sidebar:
        st.header(f"👤 {st.session_state.user_email.split('@')[0]}")
        if st.button("Logout", type="secondary"):
            st.session_state.logged_in = False
            st.session_state.analysis_result = None # Logout වෙනකොට Data මකන්න
            st.rerun()
        
        st.markdown("---")
        allowed, count = check_limits(st.session_state.user_doc_id)
        remaining = 5 - count
        st.write(f"**Daily Limit:** {count}/5 Used")
        st.progress(min(count / 5, 1.0))
        
        if not allowed:
            st.error("🚫 Limit Reached")
        else:
            st.success(f"✅ {remaining} Analysis Left")

    st.markdown("<h1 style='text-align: center;'>🌊 Elliott Wave AI Analyst</h1>", unsafe_allow_html=True)
    st.markdown("---")

    col1, col2 = st.columns(2)
    pairs = {
        "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "JPY=X",
        "USD/CHF": "CHF=X", "AUD/USD": "AUDUSD=X", "XAU/USD (Gold)": "GC=F"
    }
    
    with col1:
        pair_name = st.selectbox("Select Asset", list(pairs.keys()))
    with col2:
        tf = st.selectbox("Timeframe", ["15m", "30m", "1h", "4h", "1d"])

    st.markdown("###")
    analyze_btn = st.button(f"⚡ Analyze {pair_name} Market", disabled=not allowed)

    if not allowed:
        st.warning("⚠️ Daily limit reached. Come back tomorrow!")

    # බොත්තම එබූ විට ක්‍රියාත්මක වන කොටස
    if analyze_btn and allowed:
        with st.status("🧠 AI is thinking...", expanded=True) as status:
            st.write("Fetching Market Data...")
            price_data = get_forex_data(pairs[pair_name], tf)
            theory, rules = get_theory()
            
            st.write("Generating Prediction...")
            model = genai.GenerativeModel('gemini-2.0-flash-exp')
            prompt = f"""
            Role: Expert Elliott Wave Forex Analyst.
            Task: Analyze {pair_name} on {tf} timeframe.
            Data: Price: {price_data}, Rules: {rules}, Theory: {theory}
            Output: Signal (BUY/SELL/WAIT), Entry, SL, TP1, TP2, TP3 & Reasoning.
            """
            
            try:
                response = model.generate_content(prompt)
                
                # 1. Result එක Session State එකේ සේව් කරනවා
                st.session_state.analysis_result = response.text
                st.session_state.analyzed_pair = pair_name
                
                # 2. Usage එක අප්ඩේට් කරනවා
                update_usage(st.session_state.user_doc_id)
                
                status.update(label="✅ Analysis Complete!", state="complete", expanded=False)
                
                # 3. පිටුව රීෆ්‍රෙෂ් කරනවා (Sidebar එක අප්ඩේට් වෙන්න)
                st.rerun()
                
            except Exception as e:
                st.error(f"AI Error: {e}")

    # --- RESULT DISPLAY SECTION (බොත්තමෙන් එළියේ) ---
    # පිටුව රීෆ්‍රෙෂ් වුනාට පස්සේ මෙය ක්‍රියාත්මක වී Result එක පෙන්වයි
    if st.session_state.analysis_result:
        st.markdown("---")
        st.subheader(f"📊 Analysis Result: {st.session_state.analyzed_pair}")
        st.markdown(st.session_state.analysis_result)
