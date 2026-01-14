import streamlit as st
import google.generativeai as genai
import firebase_admin
from firebase_admin import credentials, firestore
import yfinance as yf
import pandas as pd
from datetime import datetime
import pytz

# --- CONFIGURATION & SETUP ---
st.set_page_config(page_title="Elliott Wave AI Forex Bot", layout="wide")

# 1. Gemini API Key Setup
if "GEMINI_API_KEY" in st.secrets:
    genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
else:
    st.error("Gemini API Key not found in Secrets!")

# --- PRIVATE KEY FIX FUNCTION (මේකෙන් තමයි අවුල හදන්නේ) ---
def fix_private_key(key_string):
    # 1. \n අකුරු හරියට replace කිරීම
    fixed_key = key_string.replace("\\n", "\n")
    # 2. මුලට සහ අගට හිස් ඉඩ තිබේ නම් ඉවත් කිරීම
    fixed_key = fixed_key.strip()
    return fixed_key

# 2. Firebase Setup
if not firebase_admin._apps:
    try:
        if "firebase" in st.secrets:
            # Secrets Dictionary එකක් ලෙස ගන්න
            key_dict = dict(st.secrets["firebase"])
            
            # Key එක සුද්ද කරලා ආපහු දානවා
            if "private_key" in key_dict:
                key_dict["private_key"] = fix_private_key(key_dict["private_key"])
            
            cred = credentials.Certificate(key_dict)
            firebase_admin.initialize_app(cred)
        else:
            st.error("Firebase secrets not found!")
            
    except Exception as e:
        # Error එක ආවොත් ඒක පැහැදිලිව පෙන්වන්න
        st.error(f"⚠️ Firebase Connection Error: {e}")
        st.write("Check your Streamlit Secrets format.")

# Database Client
try:
    db = firestore.client()
except Exception as e:
    db = None 

# --- HELPER FUNCTIONS ---

def get_current_date():
    tz = pytz.timezone('Asia/Colombo')
    return datetime.now(tz).strftime("%Y-%m-%d")

def check_login(email, password):
    if db is None: return False, "Database Connection Failed"
    try:
        user_ref = db.collection("users").document(email)
        user_doc = user_ref.get()
        
        if user_doc.exists:
            user_data = user_doc.to_dict()
            if user_data.get("password") == password:
                return True, user_data
            else:
                return False, "Incorrect Password"
        else:
            return False, "User not found"
    except Exception as e:
        return False, str(e)

def check_and_update_usage(email):
    if db is None: return False, 0
    today = get_current_date()
    user_ref = db.collection("users").document(email)
    
    try:
        user_doc = user_ref.get()
        if user_doc.exists:
            data = user_doc.to_dict()
            last_date = data.get("last_usage_date", "")
            current_count = data.get("daily_count", 0)
            
            if last_date != today:
                user_ref.update({
                    "last_usage_date": today,
                    "daily_count": 0
                })
                return True, 0 
            
            elif current_count < 5:
                return True, current_count
            else:
                return False, current_count 
    except:
        pass
    return False, 0

def increment_usage(email):
    if db is None: return
    user_ref = db.collection("users").document(email)
    user_ref.update({"daily_count": firestore.Increment(1)})

@st.cache_data
def get_forex_pairs():
    return {
        "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "JPY=X",
        "USD/CHF": "CHF=X", "USD/CAD": "CAD=X", "AUD/USD": "AUDUSD=X",
        "NZD/USD": "NZDUSD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
        "GBP/JPY": "GBPJPY=X"
    }

def get_live_price_data(ticker, timeframe):
    tf_map = {"15m":"15m", "30m":"30m", "1h":"1h", "2h":"1h", "4h":"1h", "1d":"1d", "1w":"1wk"}
    try:
        period = "5d" if "m" in timeframe or "h" in timeframe else "1mo"
        data = yf.download(tickers=ticker, period=period, interval=tf_map[timeframe], progress=False)
        if not data.empty:
            return data.tail(20).to_string()
    except:
        return "Price data currently unavailable."
    return "Data not found."

def get_theory_data():
    if db is None: return "No DB", "No DB"
    try:
        theory = db.collection("ElliottTheory").document("PDF_Data").get().to_dict()
        rules = db.collection("ElliottTheory").document("Technical_Rules").get().to_dict()
        return theory, rules
    except:
        return "Hierarchy data not found.", "Rules data not found."

# --- MAIN APP LOGIC ---

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "user_email" not in st.session_state:
    st.session_state.user_email = ""

# --- LOGIN SCREEN ---
if not st.session_state.logged_in:
    st.title("🔐 Login to Forex AI Bot")
    
    email = st.text_input("Email Address")
    password = st.text_input("Password", type="password")
    
    if st.button("Login"):
        success, msg = check_login(email, password)
        if success:
            st.session_state.logged_in = True
            st.session_state.user_email = email
            st.rerun()
        else:
            st.error(f"Login Failed: {msg}")

# --- DASHBOARD SCREEN ---
else:
    st.sidebar.title(f"User: {st.session_state.user_email}")
    if st.sidebar.button("Logout"):
        st.session_state.logged_in = False
        st.session_state.user_email = ""
        st.rerun()

    is_allowed, current_count = check_and_update_usage(st.session_state.user_email)
    remaining = 5 - current_count
    
    st.sidebar.markdown("---")
    st.sidebar.markdown(f"**Daily Usage:** {current_count}/5")
    
    if not is_allowed:
        st.sidebar.error("Daily Limit Reached!")
    else:
        st.sidebar.success(f"{remaining} Analysis left for today.")

    st.title("🌊 Elliott Wave AI Forex Prediction Bot")

    pairs_dict = get_forex_pairs()
    selected_pair_name = st.sidebar.selectbox("Select Forex Pair", list(pairs_dict.keys()))
    ticker_symbol = pairs_dict[selected_pair_name]
    timeframe = st.sidebar.selectbox("Select Timeframe", ["15m", "30m", "1h", "2h", "4h", "1d", "1w"])

    generate_btn = st.button(f"Generate {timeframe} Analysis", disabled=not is_allowed)

    if not is_allowed:
        st.warning("⚠️ You have reached your daily limit of 5 analyses. Please come back tomorrow.")
    
    if generate_btn and is_allowed:
        with st.spinner(f"Running Analysis on {selected_pair_name}..."):
            increment_usage(st.session_state.user_email)
            
            theory_hierarchy, technical_logic = get_theory_data()
            price_summary = get_live_price_data(ticker_symbol, timeframe)
            
            model = genai.GenerativeModel('gemini-2.0-flash-exp')
            
            prompt = f"""
            You are a Master Elliott Wave Technical Analyst for the Forex Market.
            Analyze {selected_pair_name} ({ticker_symbol}) on a {timeframe} timeframe.

            CORE THEORY (From DB): {theory_hierarchy}
            TECHNICAL RULES (From DB): {technical_logic}
            LIVE PRICE ACTION (Last 20 Candles): {price_summary}

            YOUR MISSION:
            1. Identify the wave count: Is it Motive or Corrective?
            2. Identify extensions.
            3. Check for structures like Flats or Zigzags.
            4. Provide a high-accuracy signal (80%+): BUY, SELL, or WAIT.
            5. Provide Entry, SL, and 5 TP levels.
            6. Explain reasoning based solely on Technical Structure (No News).
            """

            try:
                response = model.generate_content(prompt)
                st.subheader(f"💱 {selected_pair_name} - {timeframe} Signal Report")
                st.markdown("---")
                st.markdown(response.text)
                st.rerun()
                
            except Exception as e:
                st.error(f"Analysis Error: {e}")

    st.sidebar.markdown("---")
    st.sidebar.info("System resets daily at midnight (Sri Lanka Time).")
