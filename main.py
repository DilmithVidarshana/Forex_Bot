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

# Firebase සහ Gemini සඳහා Secrets භාවිතා කිරීම (Streamlit Cloud සඳහා)
# ඔබ මෙය Local run කරනවා නම් .streamlit/secrets.toml ෆයිල් එකක් සාදා එහි යතුරු දමන්න.
if "GEMINI_API_KEY" in st.secrets:
    genai.configure(api_key=st.secrets["GEMINI_API_KEY"])
else:
    st.error("Gemini API Key not found in Secrets!")

# Firebase Initialization using Secrets (JSON file path එක වෙනුවට)
if not firebase_admin._apps:
    try:
        # Streamlit secrets වලින් firebase තොරතුරු ලබා ගැනීම
        key_dict = dict(st.secrets["firebase"])
        cred = credentials.Certificate(key_dict)
        firebase_admin.initialize_app(cred)
    except Exception as e:
        st.error(f"Firebase Login Error: {e}")

db = firestore.client()

# --- HELPER FUNCTIONS ---

def get_current_date():
    # ශ්‍රී ලංකා වේලාව අනුව අද දිනය ලබා ගැනීම
    tz = pytz.timezone('Asia/Colombo')
    return datetime.now(tz).strftime("%Y-%m-%d")

def check_login(email, password):
    try:
        # User collection එකේ email එක document ID එක ලෙස හෝ field එකක් ලෙස තිබිය හැක
        # මෙතැනදී අපි උපකල්පනය කරමු 'users' collection එකේ document ID එක email එක කියා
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
    today = get_current_date()
    user_ref = db.collection("users").document(email)
    user_doc = user_ref.get()

    if user_doc.exists:
        data = user_doc.to_dict()
        last_date = data.get("last_usage_date", "")
        current_count = data.get("daily_count", 0)

        # දිනය වෙනස් වී ඇත්නම් reset කරන්න
        if last_date != today:
            user_ref.update({
                "last_usage_date": today,
                "daily_count": 0
            })
            return True, 0 # Usage is 0 (allowed)

        # අද දිනය නම් ලිමිට් එක පරීක්ෂා කරන්න (Limit = 5)
        elif current_count < 5:
            return True, current_count
        else:
            return False, current_count # Limit exceeded

    return False, 0

def increment_usage(email):
    user_ref = db.collection("users").document(email)
    # Count එක 1කින් වැඩි කිරීම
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
    try:
        theory = db.collection("ElliottTheory").document("PDF_Data").get().to_dict()
        rules = db.collection("ElliottTheory").document("Technical_Rules").get().to_dict()
        return theory, rules
    except:
        return "Hierarchy data not found.", "Rules data not found."

# --- MAIN APP LOGIC ---

# Session State for Login Handling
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
            st.rerun() # Refresh page
        else:
            st.error(f"Login Failed: {msg}")

# --- DASHBOARD SCREEN ---
else:
    # Sidebar
    st.sidebar.title(f"User: {st.session_state.user_email}")
    if st.sidebar.button("Logout"):
        st.session_state.logged_in = False
        st.session_state.user_email = ""
        st.rerun()

    # Limit Check before showing controls
    is_allowed, current_count = check_and_update_usage(st.session_state.user_email)
    remaining = 5 - current_count

    st.sidebar.markdown("---")
    st.sidebar.markdown(f"**Daily Usage:** {current_count}/5")

    if not is_allowed:
        st.sidebar.error("Daily Limit Reached!")
    else:
        st.sidebar.success(f"{remaining} Analysis left for today.")

    st.title("🌊 Elliott Wave AI Forex Prediction Bot")

    # Main Tool UI
    pairs_dict = get_forex_pairs()
    selected_pair_name = st.sidebar.selectbox("Select Forex Pair", list(pairs_dict.keys()))
    ticker_symbol = pairs_dict[selected_pair_name]
    timeframe = st.sidebar.selectbox("Select Timeframe", ["15m", "30m", "1h", "2h", "4h", "1d", "1w"])

    # Button Logic (Disable if limit reached)
    generate_btn = st.button(f"Generate {timeframe} Analysis", disabled=not is_allowed)

    if not is_allowed:
        st.warning("⚠️ You have reached your daily limit of 5 analyses. Please come back tomorrow.")

    if generate_btn and is_allowed:
        with st.spinner(f"Running Analysis on {selected_pair_name}..."):
            # 1. Increment Usage First
            increment_usage(st.session_state.user_email)

            # 2. Get Data
            theory_hierarchy, technical_logic = get_theory_data()
            price_summary = get_live_price_data(ticker_symbol, timeframe)

            # 3. AI Generation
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

                # Update UI count immediately
                st.rerun()

            except Exception as e:
                st.error(f"Analysis Error: {e}")

    st.sidebar.markdown("---")
    st.sidebar.info("System resets daily at midnight (Sri Lanka Time).")