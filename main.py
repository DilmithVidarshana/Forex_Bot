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

# Custom CSS for better UI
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
    .metric-card {
        background-color: #1E1E1E;
        padding: 15px;
        border-radius: 10px;
        text-align: center;
        border: 1px solid #333;
    }
    </style>
""", unsafe_allow_html=True)

# --- 2. SECURE CONNECTION SETUP ---

# Gemini API Connection
if "GEMINI_API_KEY" in st.secrets:
    genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
else:
    st.error("⚠️ Gemini API Key not found!")

# Firebase Connection (JSON String Method - 100% Works)
if not firebase_admin._apps:
    try:
        if "firebase_json" in st.secrets:
            # Parse the JSON string from secrets
            cred_info = json.loads(st.secrets["firebase_json"])
            cred = credentials.Certificate(cred_info)
            firebase_admin.initialize_app(cred)
        else:
            st.error("⚠️ Firebase credentials not found in secrets!")
    except Exception as e:
        st.error(f"❌ Connection Error: {e}")

# Database Client
try:
    db = firestore.client()
except:
    db = None

# --- 3. HELPER FUNCTIONS ---

def get_sl_time():
    tz = pytz.timezone('Asia/Colombo')
    return datetime.now(tz).strftime("%Y-%m-%d")

def check_login(email, password):
    if not db: return False, "Database not connected"
    try:
        doc = db.collection("users").document(email).get()
        if doc.exists:
            data = doc.to_dict()
            if data.get("password") == password:
                return True, data
            else:
                return False, "Invalid Password"
        return False, "User not found"
    except Exception as e:
        return False, str(e)

def check_limits(email):
    if not db: return False, 0
    today = get_sl_time()
    ref = db.collection("users").document(email)
    
    try:
        doc = ref.get()
        if doc.exists:
            data = doc.to_dict()
            last_date = data.get("last_usage_date", "")
            count = data.get("daily_count", 0)
            
            # Reset if new day
            if last_date != today:
                ref.update({"last_usage_date": today, "daily_count": 0})
                return True, 0
            # Check limit
            elif count < 5:
                return True, count
            else:
                return False, count
    except:
        pass
    return False, 0

def update_usage(email):
    if db:
        db.collection("users").document(email).update({
            "daily_count": firestore.Increment(1)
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

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
    st.session_state.user_email = ""

# --- LOGIN SCREEN ---
if not st.session_state.logged_in:
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("<h1 style='text-align: center;'>🌊 Forex AI Login</h1>", unsafe_allow_html=True)
        st.markdown("---")
        
        email = st.text_input("📧 Email Address")
        password = st.text_input("🔑 Password", type="password")
        
        if st.button("🚀 Access System"):
            success, msg = check_login(email, password)
            if success:
                st.session_state.logged_in = True
                st.session_state.user_email = email
                st.rerun()
            else:
                st.error(f"Login Failed: {msg}")

# --- MAIN DASHBOARD ---
else:
    # Sidebar Info
    with st.sidebar:
        st.header(f"👤 {st.session_state.user_email.split('@')[0]}")
        if st.button("Logout", type="secondary"):
            st.session_state.logged_in = False
            st.rerun()
        
        st.markdown("---")
        
        # Limit Checker
        allowed, count = check_limits(st.session_state.user_email)
        remaining = 5 - count
        
        # Visual Progress Bar for Limits
        st.write(f"**Daily Limit:** {count}/5 Used")
        st.progress(count / 5)
        
        if not allowed:
            st.error("🚫 Limit Reached")
        else:
            st.success(f"✅ {remaining} Analysis Left")

    # Main Content
    st.markdown("<h1 style='text-align: center;'>🌊 Elliott Wave AI Analyst</h1>", unsafe_allow_html=True)
    st.markdown("<p style='text-align: center; color: gray;'>Professional Forex Analysis System with Gemini 2.0</p>", unsafe_allow_html=True)
    st.markdown("---")

    # Input Section
    col1, col2 = st.columns(2)
    
    pairs = {
        "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "JPY=X",
        "USD/CHF": "CHF=X", "AUD/USD": "AUDUSD=X", "XAU/USD (Gold)": "GC=F"
    }
    
    with col1:
        pair_name = st.selectbox("Select Asset", list(pairs.keys()))
    with col2:
        tf = st.selectbox("Timeframe", ["15m", "30m", "1h", "4h", "1d"])

    # Generate Button
    st.markdown("###")
    analyze_btn = st.button(f"⚡ Analyze {pair_name} Market", disabled=not allowed)

    if not allowed:
        st.warning("⚠️ You have reached your daily limit of 5 trades. Please come back tomorrow.")

    if analyze_btn and allowed:
        with st.status("🧠 AI is thinking...", expanded=True) as status:
            st.write("Fetching Live Market Data...")
            price_data = get_forex_data(pairs[pair_name], tf)
            
            st.write("Retrieving Elliott Wave Rules...")
            theory, rules = get_theory()
            
            st.write("Generating Prediction...")
            
            # AI Generation
            model = genai.GenerativeModel('gemini-2.0-flash-exp')
            prompt = f"""
            Role: Expert Elliott Wave Forex Analyst.
            Task: Analyze {pair_name} on {tf} timeframe.
            
            Data:
            - Recent Price (OHLC): {price_data}
            - Theory Rules: {theory}
            - Technical Rules: {rules}
            
            Output Format:
            1. **Wave Count**: Current position in the cycle.
            2. **Trend**: Bullish/Bearish.
            3. **Signal**: BUY / SELL / WAIT (Confidence %).
            4. **Trade Setup**:
               - Entry: [Price]
               - Stop Loss: [Price]
               - Take Profit 1: [Price]
               - Take Profit 2: [Price]
               - Take Profit 3: [Price]
            5. **Reasoning**: Brief technical explanation.
            """
            
            try:
                response = model.generate_content(prompt)
                update_usage(st.session_state.user_email)
                status.update(label="✅ Analysis Complete!", state="complete", expanded=False)
                
                # Display Results
                st.markdown("---")
                st.subheader(f"📊 Analysis Result: {pair_name}")
                st.markdown(response.text)
                
                # Refresh limits display
                st.rerun()
                
            except Exception as e:
                st.error(f"AI Error: {e}")
